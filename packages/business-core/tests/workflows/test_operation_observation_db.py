"""Synthetic data, restricted role, and only the disposable kino_test database."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from restaurant.access.public import AuthenticatedUser, StoreNotFoundError
from restaurant.inventory.public import Ingredient, Recipe
from restaurant.shared.idempotency import InputHasher, KeyReused, ResultUnavailable
from restaurant.shared.money import Money
from restaurant.workflows.operating import Operations, ProductionMap
from restaurant.workflows.operation_closing import ClosingDesk, PinEvidence, SourceTotal
from restaurant.workflows.operation_observation import ManualClosing, Observations
from restaurant.workflows.operation_pressure import KitchenMonitor
from restaurant.workflows.ticket import Action
from sqlalchemy import text

pytestmark = pytest.mark.integration
DDL = Path(__file__).resolve().parents[4] / "deploy/optional/store_operations.sql"
GAP = timedelta(minutes=2)
STEPS = ("open_worksheet", "enter_total", "enter_total", "back_to_ledger")


@pytest.fixture
def stores(synthetic_order, migrator_engine):
    service, item = synthetic_order
    other = uuid4()
    with migrator_engine.begin() as db:
        assert db.scalar(text("SELECT current_database()")) == "kino_test"
        db.execute(text(DDL.read_text()))
        db.execute(
            text("INSERT INTO access.stores(id,name,created_at) VALUES(:s,'B',now())"),
            dict(s=other),
        )
        db.execute(
            text(
                "INSERT INTO access.memberships(store_id,user_id,role,created_at) "
                "VALUES(:s,:u,'owner',now())"
            ),
            dict(s=other, u=service.user.id),
        )
    try:
        rules = ProductionMap(
            service.store_id, {(item, ()): ("L", 1)}, {item: True}, {("box", "개"): 20}
        )
        a = Operations(service.access, service.user, service.store_id, rules)
        b = replace(a, store=other, rules=replace(rules, store=other))
        yield a, b, service, item
    finally:
        with migrator_engine.begin() as db:
            db.exec_driver_sql("DROP SCHEMA kino_ops CASCADE")
            db.execute(text("DELETE FROM access.memberships WHERE store_id=:s"), dict(s=other))
            db.execute(text("DELETE FROM access.stores WHERE id=:s"), dict(s=other))


def trace(ops):
    return Observations(
        ops,
        capacity=20,
        retention=timedelta(days=10),
        allow=lambda ctx, action: ctx.store_id == ops.store,
        verified_manual=lambda ctx, row: row.store == ctx.store_id,
    )


def test_minimized_replay_and_restore_never_revive_removed_rows(stores, app_engine):
    a, b, _, _ = stores
    now = datetime.now(UTC)
    ref, erased = uuid4(), uuid4()
    with pytest.raises(PermissionError):
        Observations(a).results()
    with pytest.raises(StoreNotFoundError):
        trace(replace(a, user=AuthenticatedUser(uuid4()))).results()
    for ops in (a, b):
        book = trace(ops)
        assert not book.collect(ref, {"count": 1, "memo": "PRIVATE"}, now + GAP)
        assert book.collect(ref, {"count": 1}, now + GAP)
        assert book.collect(erased, {"count": 2}, now + GAP * 2)
        with pytest.raises(KeyReused):
            book.collect(ref, {"count": 2}, now + GAP)
        book.backup()
        assert book.results() == {}
    with a._open() as (_, tx):
        old_image = tx.load(a.store, "trace-backup", a.store)
    trace(a).erase(erased)
    with a._open() as (_, tx):
        tx.save(a.store, "trace-backup", a.store, old_image)
        tx.save(a.store, "trace", a.store, ())
    assert trace(a).recover() == 1
    assert trace(a).recover() == 0
    assert trace(a).results() == {ref: 1}
    assert trace(b).recover() == 2
    assert trace(b).results() == {ref: 1, erased: 2}
    with a._open() as (_, tx):
        assert not tx.db.scalar(
            text(
                "SELECT count(*) FROM kino_ops.entries WHERE "
                "store_id=:s AND value::text LIKE '%PRIVATE%'"
            ),
            dict(s=a.store),
        )
    with app_engine.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM kino_ops.entries")) == 0
    expired = trace(replace(a, clock=lambda: now + GAP))
    assert expired.recover() == 0 and expired.results() == {}
    assert not expired.collect(ref, {"count": 1}, now + GAP * 3)
    trace(b).withdraw()
    assert not trace(b).collect(uuid4(), {"count": 1}, now + GAP)
    assert trace(b).recover() == 0 and trace(b).results() == {}


def test_foreign_backup_cannot_supply_matching_counts(stores):
    a, b, _, _ = stores
    ref, until = uuid4(), datetime.now(UTC) + GAP
    for ops in (a, b):
        assert trace(ops).collect(ref, {"count": 1}, until)
    trace(a).backup()
    with a._open() as (_, tx):
        image = tx.load(a.store, "trace-backup", a.store)
    with b._open() as (_, tx):
        tx.save(b.store, "trace-backup", b.store, image)
    with pytest.raises(PermissionError):
        trace(b).recover()
    assert trace(b).results() == {}
    assert trace(a).recover() == 1


def test_flow_is_bound_to_replayed_manual_days_and_actor_rejection(stores):
    a, b, _, _ = stores
    now = datetime.now(UTC)
    a = replace(a, clock=lambda: now)
    for n in range(6):
        row = ManualClosing(a.store, uuid4(), now.date() - timedelta(days=n + 1), STEPS, n < 5)
        assert trace(a).manual(row, now + timedelta(days=9))
        with pytest.raises(KeyReused):
            trace(a).manual(replace(row, success=not row.success), now + timedelta(days=9))
    assert trace(a).proposal(peak=False) is None
    assert trace(a).recover() == 6
    assert trace(a).proposal(peak=True) is None
    shown = trace(a).proposal(peak=False)
    assert (shown.summary.days, shown.summary.successes) == (6, 5)
    assert trace(a).proposal(peak=False) is None
    with pytest.raises(PermissionError):
        trace(b).reject(shown.ref)
    trace(a).reject(shown.ref)
    assert trace(a).proposal(peak=False) is None
    later = replace(a, clock=lambda: now + timedelta(days=7))
    assert trace(later).proposal(peak=False) is not None
    trace(later).withdraw()
    assert trace(later).proposal(peak=False) is None


def test_live_load_and_pin_guarded_current_total(stores):
    a, b, service, item = stores
    receipt = service.create(
        {"items": [{"menu_item_id": str(item), "quantity": 6}]},
        key="six",
        correlation_id=uuid4(),
        hasher=InputHasher(active=1, keys={1: b"q" * 32}),
    )
    order, day = UUID(receipt.body["id"]), date.fromisoformat(receipt.body["business_date"])
    monitor = KitchenMonitor(a, max_gap=timedelta(seconds=10), allow=lambda ctx: True)
    with pytest.raises(PermissionError):
        KitchenMonitor(a).sample()
    with pytest.raises(PermissionError):
        KitchenMonitor(a, allow=lambda ctx: True).sample()
    assert monitor.sample() is None
    now = datetime.now(UTC)
    desk = ClosingDesk(
        a,
        session=uuid4(),
        allow=lambda ctx, target: True,
        verified_pin=lambda target: PinEvidence(target, now, now + GAP),
    )
    with pytest.raises(ResultUnavailable):
        desk.read(a.store, day)
    a.publish(Recipe(a.store, "L", 1, (Ingredient("box", "개", 1),)), "recipe")
    a.prepare(order)
    for blocked in (
        ClosingDesk(a),
        replace(desk, allow=None),
        replace(desk, verified_pin=lambda t: True),
    ):
        with pytest.raises(PermissionError):
            blocked.read(a.store, day)
    with pytest.raises(PermissionError):
        desk.read(b.store, day)
    closing = desk.read(a.store, day)
    assert closing.total.amount == 125400
    source = SourceTotal(
        uuid4(),
        a.store,
        day,
        closing.cutoff,
        "csv",
        "pos",
        "order_total",
        "no_discount",
        "no_cancellation",
        Money.won(125300),
    )
    with pytest.raises(PermissionError):
        desk.read(a.store, day, source=source)
    comparison = replace(desk, verified_source=lambda ctx, target, data: data == source)
    assert comparison.read(a.store, day, source=source).delta == -100
    with pytest.raises(PermissionError):
        comparison.read(a.store, day, source=replace(source, store=b.store))
    assert desk.read(a.store, day - timedelta(days=1)).total.amount == 0
    assert replace(monitor, operations=b).sample().level == "light"
    assert (
        replace(monitor, operations=replace(a, rules=replace(a.rules, pizza={}))).sample() is None
    )
    now_sample = datetime.now(UTC)
    for second in range(0, 601, 5):
        at = now_sample + timedelta(seconds=second)
        sample = replace(monitor, operations=replace(a, clock=lambda at=at: at)).sample()
        assert sample.waiting == 6
        assert sample.busy_for == timedelta(seconds=second)
        assert sample.valid_until == at + timedelta(seconds=10)
    assert sample.suggest(at, enabled=True, rejected=False) == "consider_pause"
    later = replace(a, clock=lambda: at)
    for n in range(5):
        row = ManualClosing(a.store, uuid4(), day - timedelta(days=n + 1), STEPS, True)
        assert trace(later).manual(row, at + timedelta(days=1))
    assert trace(later).recover() == 5
    assert trace(later).proposal(peak=False) is None
    later.start(order, 1, "start")
    later.kitchen(Action(a.store, order, 2, "insert", revision=1), "insert")
    assert replace(monitor, operations=later).sample().oven == 6
    due = replace(a, clock=lambda: at + timedelta(minutes=6))
    ticket = due.expire_due()[0]
    assert replace(monitor, operations=due).sample().estimated_packing == 6
    due.kitchen(Action(a.store, order, ticket.version, "staff", revision=1), "done")
    assert replace(monitor, operations=due).sample().level == "light"
    assert trace(due).proposal(peak=False) is not None
    with pytest.raises(PermissionError):
        replace(desk, operations=due).read(a.store, day)
