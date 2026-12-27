"""Exercise committed POS orders through a real RLS-scoped operational store."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from restaurant.access.public import AuthenticatedUser, StoreNotFoundError
from restaurant.inventory.public import Ingredient, Recipe, stock
from restaurant.shared.idempotency import BusinessRejected, InputHasher, KeyReused
from restaurant.workflows.operating import Operations, ProductionMap
from restaurant.workflows.reservations import Booking
from restaurant.workflows.ticket import Action
from sqlalchemy import text

pytestmark = pytest.mark.integration
DDL = Path(__file__).resolve().parents[4] / "deploy/optional/store_operations.sql"


@pytest.fixture
def ops(synthetic_order, migrator_engine):
    service, item = synthetic_order
    with migrator_engine.begin() as conn:
        assert conn.scalar(text("select current_database()")) == "kino_test"
        conn.execute(text(DDL.read_text()))
    try:
        request = {"items": [{"menu_item_id": str(item), "quantity": 2}]}
        receipt = service.create(
            request,
            key="accepted",
            correlation_id=uuid4(),
            hasher=InputHasher(active=1, keys={1: b"q" * 32}),
        )
        order = UUID(receipt.body["id"])
        store = service.store_id
        rules = ProductionMap(store, {(item, ()): ("L", 1)}, {item: True}, {("도우", "g"): 1200})
        session = Operations(service.access, service.user, store, rules)
        yield session, order
    finally:
        with migrator_engine.begin() as conn:
            conn.exec_driver_sql("DROP SCHEMA kino_ops CASCADE")


def seed(session):
    session.publish(Recipe(session.store, "L", 1, (Ingredient("도우", "g", 415),)), "recipe")


def test_takeout_projection_is_atomic_and_preserves_original_prices(ops):
    session, order = ops
    with pytest.raises(BusinessRejected):
        session.prepare(order)
    assert session.read(order) is None
    seed(session)
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: session.prepare(order), range(2))
    assert a == b
    assert a.sale.order.total.amount == 41800
    assert a.ticket.revision == 1
    assert session.balance("도우", "g") == stock.Balance(1200, 830, 0)
    assert session.prepare(order) == a
    assert session.read(order) == a
    with pytest.raises(StoreNotFoundError):
        replace(session, user=AuthenticatedUser(uuid4())).read(order)
    with pytest.raises(PermissionError):
        replace(session, store=uuid4()).prepare(order)


def test_oven_timeout_never_consumes_staff_replay_consumes_once(ops):
    session, order = ops
    seed(session)
    session.prepare(order)
    s = session.store
    session.start(order, 1, "begin")
    action = Action(s, order, 2, "insert", revision=1)
    baked = session.kitchen(action, "oven")
    assert baked == session.kitchen(action, "oven")
    with pytest.raises(KeyReused):
        session.kitchen(replace(action, name="staff"), "oven")
    assert session.balance("도우", "g").consumed == 0
    with pytest.raises(BusinessRejected):
        session.kitchen(Action(s, order, 3, "timer", revision=1), "too-soon")
    later = replace(session, clock=lambda: datetime.now(UTC) + timedelta(minutes=7))
    timer = later.kitchen(Action(s, order, 3, "timer", revision=1), "due")
    assert timer.actual is None and later.balance("도우", "g").consumed == 0
    done = Action(s, order, timer.version, "staff", revision=1)
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: later.kitchen(done, "finish"), range(2))
    assert a == b and a.actual is not None
    assert session.read(order).ticket == a
    assert session.balance("도우", "g") == stock.Balance(1200, 0, 830)


def test_reservation_replacement_invalidates_previous_reminder(ops):
    session, order = ops
    now = datetime.now(UTC)
    first = Booking(session.store, order, 0, now + timedelta(minutes=10))
    session.book(first, "first")
    moved = session.book(replace(first, version=1, at=now + timedelta(hours=2)), "move")
    assert session.release_due() == []
    later = replace(session, clock=lambda: now + timedelta(hours=2))
    assert later.release_due() == [replace(moved, released=True)]
    assert later.release_due() == []


def test_revision_manual_collection_and_receipt_are_durable(ops):
    from restaurant.orders.public import Confirmation, Edit
    from restaurant.shared.money import Money
    from restaurant.workflows.slips import Issue

    session, order = ops
    seed(session)
    current = session.prepare(order)
    displayed = current.sale.order.snapshot.items[0].unit_price
    edit = Edit(session.store, order, 1, (1,), (), displayed.amount)
    preview = session.quote(edit)
    with pytest.raises(PermissionError):
        session.modify(edit, "edit", preview)
    session = replace(
        session,
        approve=lambda target: target.command == edit and target.preview == preview,
        can_collect=lambda ctx, cmd: cmd.order == order,
        can_issue=lambda ctx: True,
    )
    receipt = session.issue(Issue(session.store, order, "customer"), "receipt")
    assert session.issue(Issue(session.store, order, "customer"), "receipt") == receipt
    changed = session.modify(edit, "edit", preview)
    assert session.modify(edit, "edit", preview) == changed
    assert changed.total == displayed
    assert session.balance("도우", "g").reserved == 415
    assert session.slips(order)[0].content.amount == Money.won(41800)
    collected = Confirmation(
        session.store,
        order,
        uuid4(),
        2,
        current.sale.bill.order_day,
        "cash",
        Money.won(10000),
        True,
        displayed_total=displayed,
    )
    session.collect(collected, "collect")
    session.collect(collected, "collect")
    assert session.ledger(order).outstanding == 10900
    assert session.read(order).sale.order.version == 2


def test_cancel_after_staff_completion_keeps_consumption_and_no_reason(ops):
    from restaurant.orders.public import Cancel, CancelPolicy

    session, order = ops
    seed(session)
    session.prepare(order)
    s = session.store
    session.start(order, 1, "start")
    session.kitchen(Action(s, order, 2, "insert", revision=1), "insert")
    session.kitchen(Action(s, order, 3, "staff", revision=1), "done")
    session = replace(
        session,
        approve=lambda target: target.command.reason is None,
        policy=CancelPolicy(frozenset({"mistake"}), "order_day"),
    )
    cancel = Cancel(s, order, 1, (2,), reason="DO-NOT-STORE", waste=False)
    event = session.modify(cancel, "cancel")
    assert event.request.reason is None and not event.request.waste
    assert session.read(order).sale.order.cancelled
    assert session.balance("도우", "g").consumed == 830
    with session._open() as (_, tx):
        assert (
            tx.db.scalar(
                text(
                    "SELECT count(*) FROM kino_ops.commands WHERE "
                    "request::text LIKE '%DO-NOT-STORE%' OR result::text LIKE '%DO-NOT-STORE%'"
                )
            )
            == 0
        )


def test_database_enforces_tenant_and_audit_rolls_back(ops):
    from sqlalchemy.exc import DBAPIError

    session, order = ops
    with pytest.raises(DBAPIError) as violation, session._open() as (_, tx):
        tx.db.execute(
            text(
                "INSERT INTO kino_ops.entries(store_id,kind,ref,value) VALUES "
                "(:s,'ticket','null','null')"
            ),
            dict(s=uuid4()),
        )
    assert violation.value.orig.sqlstate == "42501"
    with pytest.raises(RuntimeError), session._open() as (_, tx):
        tx.audit("probe", "failed")
        tx.signal("probe", order, 1)
        raise RuntimeError
    with session._open() as (_, tx):
        assert tx.db.scalar(text("SELECT count(*) FROM kino_ops.signals")) == 0


def test_committed_order_catchup_and_automatic_due_loop(ops):
    session, order = ops
    seed(session)
    with session._open() as (_, tx):
        day = tx.db.scalar(
            text("SELECT business_date FROM orders.orders WHERE store_id=:store AND id=:id"),
            dict(store=session.store, id=order),
        )
    result = session.catch_up(day)
    assert result.prepared == (order,)
    assert result.blocked == ()
    session.start(order, 1, "start")
    session.kitchen(Action(session.store, order, 2, "insert", revision=1), "oven")
    assert session.expire_due() == []
    later = replace(session, clock=lambda: datetime.now(UTC) + timedelta(minutes=7))
    assert later.expire_due()[0].notice == "queued"
    assert later.expire_due() == []
    assert session.balance("도우", "g").consumed == 0
    with session._open() as (_, tx):
        assert (
            tx.db.scalar(text("SELECT count(*) FROM kino_ops.signals WHERE topic='order.ready'"))
            == 1
        )
