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
            conn.exec_driver_sql("DROP SCHEMA IF EXISTS kino_ops CASCADE")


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
    assert later.board()[0].status == "packing"
    assert later.board()[0].version == timer.version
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


def test_catch_up_walks_past_unavailable_source(ops, monkeypatch):
    from restaurant.shared.idempotency import ResultUnavailable
    from restaurant.workflows import operating

    session, order = ops
    seed(session)
    stale = uuid4()
    original = operating.placed_snapshot

    def load(ctx, ref):
        if ref == stale:
            raise ResultUnavailable
        return original(ctx, ref)

    monkeypatch.setattr(operating, "placed_snapshot", load)
    monkeypatch.setattr(operating, "committed_order_ids", lambda *_: (stale, order))
    result = session.catch_up(datetime.now(UTC).date(), limit=2)
    assert result.blocked == (stale,)
    assert result.prepared == (order,)
    assert result.next_anchor == order
    assert session.read(stale) is None


def test_rls_for_each_operation_table(ops, migrator_engine):
    from sqlalchemy.exc import DBAPIError

    session, order = ops
    other = uuid4()
    ids = dict(s=other, a=session.user.id, i=uuid4(), ref=order)
    with migrator_engine.begin() as db:
        db.execute(
            text("INSERT INTO access.stores(id,name,created_at) VALUES (:s,'other',now())"), ids
        )
        db.execute(
            text(
                "INSERT INTO access.memberships(store_id,user_id,role,created_at)"
                " VALUES (:s,:a,'owner',now())"
            ),
            ids,
        )
    try:
        second = replace(session, store=other, rules=replace(session.rules, store=other))
        statements = {
            "entries": "(store_id,kind,ref,value) VALUES (:s,'a','1','1')",
            "commands": "(store_id,actor_id,operation,key_id,request) VALUES (:s,:a,'a','b','1')",
            "changes": "(store_id,actor_id,kind,ref,snapshot) VALUES (:s,:a,'ticket','1','1')",
            "history": "(store_id,actor_id,operation,outcome) VALUES (:s,:a,'a','b')",
            "signals": "(store_id,signal_id,topic,entity,version) VALUES (:s,:i,'test',:ref,1)",
            "attempts": "(store_id,signal_id,consumer,token,state,attempts,due_at)"
            " VALUES (:s,:i,'a',:ref,'sending',1,now())",
        }
        columns = dict(entries="value", commands="result", signals="retired", attempts="attempts")
        with second._open() as (_, tx):
            for table, suffix in statements.items():
                tx.db.execute(text(f"INSERT INTO kino_ops.{table} {suffix}"), ids)
        with session._open() as (_, tx):
            for table, suffix in statements.items():
                with pytest.raises(DBAPIError) as error, tx.savepoint():
                    tx.db.execute(text(f"INSERT INTO kino_ops.{table} {suffix}"), ids)
                assert error.value.orig.sqlstate == "42501"
                if table in columns:
                    column = columns[table]
                    assert tx.db.scalar(text(f"SELECT count(*) FROM kino_ops.{table}")) == 0
                    assert (
                        tx.db.execute(
                            text(f"UPDATE kino_ops.{table} SET {column}={column}")
                        ).rowcount
                        == 0
                    )
                else:
                    for sql in (
                        f"SELECT * FROM kino_ops.{table}",
                        f"UPDATE kino_ops.{table} SET actor_id=actor_id",
                    ):
                        with pytest.raises(DBAPIError) as error, tx.savepoint():
                            tx.db.execute(text(sql))
                        assert error.value.orig.sqlstate == "42501"
        with second._open() as (_, tx):
            for table in columns:
                assert tx.db.scalar(text(f"SELECT count(*) FROM kino_ops.{table}")) == 1
        from restaurant.workflows.relay import Relay, Route, Worker

        seed(session)
        session.prepare(order)
        assert session.board()[0].order == order
        assert second.board() == []
        with second._open() as (_, tx):
            tx.signal("kitchen.changed", order, 1)
        seen = []
        route = Route(
            "kitchen.changed",
            "local_board",
            lambda signal: seen.append(signal.store) or "confirmed",
            lambda _: None,
        )
        assert Worker(second, (route,)).tick().outcomes == ("confirmed",)
        assert seen == [other]
        assert Relay(session, route).status(order, 1) is None
        assert Relay(second, route).status(order, 1) == "confirmed"
        assert Relay(session, route).poll() == ["confirmed"]
        assert seen == [other, session.store]
        assert second.board() == []
    finally:
        with migrator_engine.begin() as db:
            db.exec_driver_sql("DROP SCHEMA IF EXISTS kino_ops CASCADE")
            db.execute(text("DELETE FROM access.memberships WHERE store_id=:s"), ids)
            db.execute(text("DELETE FROM access.stores WHERE id=:s"), ids)


def test_one_blocked_reminder_does_not_block_batch(ops, monkeypatch):
    from restaurant.workflows import reservations

    session, first = ops
    second = uuid4()
    now = datetime.now(UTC)
    for i, ref in enumerate((first, second)):
        session.book(Booking(session.store, ref, 0, now + timedelta(minutes=20 + i)), str(ref))
    original = reservations.release

    def release(tx, row, key):
        if row.ref == first:
            tx.signal("probe", row.ref, 1)
            raise BusinessRejected("STALE")
        return original(tx, row, key)

    monkeypatch.setattr(reservations, "release", release)
    later = replace(session, clock=lambda: now + timedelta(hours=1))
    assert [r.ref for r in later.release_due()] == [second]
    with later._open() as (_, tx):
        assert not tx.due("booking", 10)
        assert not tx.db.scalar(text("SELECT count(*) FROM kino_ops.signals WHERE topic='probe'"))
    monkeypatch.setattr(reservations, "release", original)
    assert replace(session, clock=lambda: now + timedelta(hours=2)).release_due()[0].ref == first


def test_late_rejection_rolls_back_ticket_signal_stock_and_projection(ops, monkeypatch):
    from restaurant.workflows.operation_store import StoreTransaction

    session, order = ops
    seed(session)
    session.prepare(order)
    session.start(order, 1, "start")
    session.kitchen(Action(session.store, order, 2, "insert", revision=1), "oven")
    earlier = session.read(order)
    balance = session.balance("도우", "g")
    signal = StoreTransaction.signal

    def fail_after_signal(tx, topic, entity, version):
        signal(tx, topic, entity, version)
        if topic == "order.ready":
            raise BusinessRejected("LATE")

    monkeypatch.setattr(StoreTransaction, "signal", fail_after_signal)
    with pytest.raises(BusinessRejected, match="LATE"):
        session.kitchen(Action(session.store, order, 3, "staff", revision=1), "staff")
    assert session.read(order) == earlier
    assert session.balance("도우", "g") == balance
    with session._open() as (_, tx):
        assert not tx.db.scalar(
            text("SELECT count(*) FROM kino_ops.signals WHERE topic='order.ready'")
        )


def test_relay_unknown_checks_first_and_delivers_once_outside_transaction(ops):
    from restaurant.workflows.relay import Relay, Route

    session, order = ops
    seed(session)
    session.prepare(order)
    log = []

    def deliver(signal):
        # Another transaction on the same store must run without waiting for this sender.
        assert session.read(order).ticket.version == 1
        log.append(("sent", signal.id))
        raise TimeoutError

    def check(signal):
        log.append(("checked", signal.id))
        return "confirmed"

    route = Route("kitchen.changed", "local_board", deliver, check)
    worker = Relay(session, route)
    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(lambda _: worker.poll(), range(2)))
    assert sorted(map(len, outcomes)) == [0, 1]
    assert worker.poll() == []
    later = replace(session, clock=lambda: datetime.now(UTC) + timedelta(minutes=1))
    assert Relay(later, route).poll() == ["confirmed"]
    assert [k for k, _ in log] == ["sent", "checked"]
    assert log[0][1] == log[1][1]
    assert Relay(later, route).poll() == []


def test_relay_only_retries_confirmed_transient_failures(ops):
    from restaurant.workflows.relay import Relay, Route

    session, order = ops
    with session._open() as (_, tx):
        since = tx.db.scalar(text("select clock_timestamp()"))
    ref = Booking(session.store, order, 0, datetime.now(UTC))
    session.book(ref, "reserve")
    session.release_due()
    sent = []

    def send(signal):
        sent.append(signal.id)
        return "retry"

    route = Route("booking.due", "device-1", send, lambda signal: None, since)
    results = []
    for i in range(6):
        now = datetime.now(UTC) + timedelta(minutes=i)
        later = replace(session, clock=lambda instant=now: instant)
        results.extend(Relay(later, route).poll())
    assert results == ["retry", "retry", "retry", "manual"]
    assert len(set(sent)) == 1 and len(sent) == 4


def test_relay_revoked_or_cancelled_notifications_never_sent(ops):
    from restaurant.workflows.relay import Relay, Route

    session, order = ops
    with session._open() as (_, tx):
        since = tx.db.scalar(text("select clock_timestamp()"))
    ref = Booking(session.store, order, 0, datetime.now(UTC))
    session.book(ref, "reserve")
    session.release_due()
    route = Route(
        "booking.due", "device-1", lambda signal: pytest.fail("sent"), lambda signal: None, since
    )
    with pytest.raises(StoreNotFoundError):
        Relay(replace(session, user=AuthenticatedUser(uuid4())), route).poll()
    session.book(replace(ref, version=1, cancel=True), "cancel")
    assert Relay(session, route).poll() == []


def test_crash_during_print_checks_the_original_copy_and_never_reprints(ops):
    from restaurant.workflows.relay import Relay, Route
    from restaurant.workflows.slips import Issue

    session, order = ops
    seed(session)
    session.prepare(order)
    session = replace(session, can_issue=lambda ctx: True)
    first = session.issue(Issue(session.store, order, "customer"), "original")

    def interrupted(signal):
        assert signal.entity == first.id
        raise RuntimeError("power")

    route = Route("receipt.print", "receipt_bridge", interrupted, lambda signal: "retry")
    with pytest.raises(RuntimeError, match="power"):
        Relay(session, route).poll()
    assert Relay(session, route).poll() == []
    later = replace(session, clock=lambda: datetime.now(UTC) + timedelta(minutes=2))
    assert Relay(later, route).poll() == ["manual"]
    assert Relay(later, route).status(first.id, first.content.version) == "manual"


def test_worker_can_restart_after_missing_recipe_and_refresh_the_kitchen_board(ops):
    from restaurant.workflows.relay import Worker

    session, order = ops
    assert Worker(session, ()).tick().blocked == (order,)
    seed(session)
    assert Worker(session, ()).tick().blocked == ()
    rows = session.board()
    assert [(row.order, row.number, row.channel, row.status) for row in rows] == [
        (order, 1, "pos", "waiting")
    ]
    assert Worker(session, ()).tick().blocked == ()
    assert replace(session).board() == rows


def test_due_permanent_failure_stops_and_new_schedule_can_run(ops, monkeypatch):
    from restaurant.workflows import reservations

    session, order = ops
    now = datetime.now(UTC)
    booking = Booking(session.store, order, 0, now + timedelta(minutes=30))
    session.book(booking, "one")
    original = reservations.release
    calls = []

    def reject(*args):
        calls.append(1)
        raise BusinessRejected("STALE")

    monkeypatch.setattr(reservations, "release", reject)
    for i in range(6):
        later = replace(session, clock=lambda n=i: now + timedelta(minutes=2 * n))
        assert later.release_due() == []
    assert len(calls) == 4
    monkeypatch.setattr(reservations, "release", original)
    later.book(replace(booking, version=1), "new")
    assert later.release_due()[0].version == 2


@pytest.mark.parametrize(("minute", "expected"), [(59, "2030-01-01"), (60, "2030-01-02")])
def test_cancel_day_follows_store_cutoff(ops, migrator_engine, minute, expected):
    from restaurant.orders.public import Cancel, CancelPolicy

    session, order = ops
    with migrator_engine.begin() as db:
        db.execute(
            text("UPDATE access.stores SET business_day_cutoff='02:00' WHERE id=:s"),
            dict(s=session.store),
        )
    seed(session)
    session.prepare(order)
    at = datetime(2030, 1, 1, 16, 0, tzinfo=UTC) + timedelta(minutes=minute)
    ops = replace(
        session,
        clock=lambda: at,
        approve=lambda _: True,
        policy=CancelPolicy(frozenset({"mistake"}), "cancel_day"),
    )
    assert ops.business_day().isoformat() == expected
    event = ops.modify(Cancel(session.store, order, 1, (2,), reason="mistake"), "void")
    assert event.day.isoformat() == expected
    assert ops.board() == []


def test_new_consumer_cannot_replay_earlier_notifications_or_prints(ops):
    from restaurant.workflows.relay import Relay, Route

    session, ref = ops

    def fail(signal):
        pytest.fail("historical dispatch")

    with session._open() as (_, tx):
        tx.signal("booking.due", ref, 1)
        since = tx.db.scalar(text("select clock_timestamp()"))
    for topic in ("receipt.print", "order.ready", "booking.due"):
        with pytest.raises(ValueError):
            Route(topic, "new", fail, fail)
    route = Route("booking.due", "new", fail, fail, since)
    assert Relay(session, route).poll() == []
    assert Relay(session, route).status(ref, 1) is None


@pytest.mark.parametrize(
    ("topic", "consumer"),
    [
        ("kitchen.changed", "local_board"),
        ("order.ready", "external_ready"),
        ("receipt.print", "receipt_bridge"),
    ],
)
def test_aged_signal_never_auto_delivers_on_initial_start_or_restart(ops, topic, consumer):
    from restaurant.workflows.relay import Relay, Route

    session, order = ops
    with session._open() as (_, tx):
        tx.db.execute(
            text("""INSERT INTO kino_ops.signals
          (store_id,signal_id,topic,entity,version,created_at)
          VALUES(:s,:id,:topic,:entity,:version,clock_timestamp()-interval '1 day')"""),
            dict(s=session.store, id=uuid4(), topic=topic, entity=order, version=1),
        )
    if topic == "order.ready":
        seed(session)
        session.prepare(order)
        session.start(order, 1, "begin")
        session.kitchen(Action(session.store, order, 2, "insert", revision=1), "oven")
        session.kitchen(Action(session.store, order, 3, "staff", revision=1), "staff")

    def forbidden(signal):
        pytest.fail("stale signal reached sender")

    route = Route(topic, consumer, forbidden, forbidden)
    assert Relay(session, route).poll() == ["manual"]
    assert Relay(replace(session), route).poll() == []
    assert Relay(session, route).manual()[0].entity == order


def test_in_oven_change_rearms_only_new_revision_and_binds_collection_device(ops):
    from restaurant.orders.public import Cancel, Confirmation, Edit
    from restaurant.workflows.order_trail import order_trail

    session, order = ops
    seed(session)
    current = session.prepare(order)
    store, device, actor_session, external = session.store, uuid4(), uuid4(), uuid4()
    session.start(order, 1, "begin")
    baking = session.kitchen(Action(store, order, 2, "insert", revision=1), "oven")
    command = Edit(store, order, 1, (1,), (), 20900)
    session = replace(
        session,
        approve=lambda target: target.command == command,
        kitchen_edit_verified=lambda target: (
            target.ticket == baking and target.preview.after.total.amount == 20900
        ),
        can_collect=lambda ctx, cmd: cmd.order == order,
        collection_origin=lambda cmd: (device, actor_session, external),
    )
    revised = session.modify(command, "change", session.quote(command))
    assert revised.version == 2
    assert session.read(order).ticket.due is None
    assert order_trail(session, order)["items"][0]["after_total"] == 20900
    later = replace(session, clock=lambda: datetime.now(UTC) + timedelta(minutes=7))
    with pytest.raises(BusinessRejected, match="REVISION"):
        later.kitchen(Action(store, order, 3, "timer", revision=1), "old")
    payment = Confirmation(
        store,
        order,
        uuid4(),
        2,
        current.sale.bill.order_day,
        "external_card",
        revised.total,
        True,
        displayed_total=revised.total,
    )
    session.collect(payment, "confirm")
    review = session.review_cancellation(Cancel(store, order, 2, (1,), waste=True))
    assert review.refund_due == 20900 and review.review == "card_void"
    with session._open(read_only=True) as (_, tx):
        assert tx.load(store, "collection-origin", (order, 2)) == (
            store,
            order,
            2,
            device,
            actor_session,
            external,
        )
