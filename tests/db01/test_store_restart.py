"""Restart the synthetic business workflow on new, RLS-scoped DB connections."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from uuid import uuid4

import pytest
from restaurant.integrations.public import links
from restaurant.shared.db import create_db_engine
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.booking_push import Push, acknowledge, dispatch
from restaurant.workflows.ready_notice import Fulfillment, Request, notify
from restaurant.workflows.reservations import Booking, book, release
from restaurant.workflows.ticket import Ticket
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.db01.restart_store import RestartStore, installed

pytestmark = pytest.mark.integration
AT = datetime(2026, 1, 1, 18, tzinfo=UTC)


@pytest.fixture
def stores(migrator_engine, migrated_database):
    app = create_db_engine(migrated_database.url)
    try:
        with installed(migrator_engine):
            yield app, uuid4(), uuid4(), uuid4()
    finally:
        app.dispose()


def test_due_once_and_old_push_cannot_survive_reschedule_or_cancel(stores):
    app, a, b, user = stores
    ref, device = uuid4(), uuid4()

    def restart(store=a, actor=user):
        return RestartStore(
            app,
            store,
            actor,
            AT,
            cutoff=time(4),
            consent={(store, device): 1},
            online={(store, device)},
        )

    order = Booking(a, ref, 0, AT + timedelta(minutes=30))
    scheduled = book(restart(), order, "book")
    assert scheduled.due == AT
    app.dispose()
    assert book(restart(), order, "book") == scheduled
    with pytest.raises(KeyReused):
        book(restart(), replace(order, minutes=15), "book")
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(lambda _: release(restart(), scheduled, "due"), range(2))
    assert first == second and first.released
    assert restart().pending() == [first]
    assert not restart(b).pending()
    push = Push(a, ref, 1, device, 1)
    sent = dispatch(restart(actor=device), push, "send")
    app.dispose()
    assert dispatch(restart(actor=device), push, "repeat") == sent
    assert acknowledge(restart(actor=device), push, "ack").received == AT
    changed = book(restart(), replace(order, version=1, minutes=10), "edit")
    assert not restart().pending()
    assert changed.due == AT + timedelta(minutes=20)
    with pytest.raises(BusinessRejected):
        dispatch(restart(actor=device), push, "old")
    book(restart(), replace(order, version=2, cancel=True), "cancel")
    with pytest.raises(BusinessRejected):
        release(restart(), changed, "cancelled")
    assert not restart().pending()
    with pytest.raises(PermissionError):
        book(restart(b), order, "book")
    assert book(restart(b), replace(order, store=b), "book").store == b


def test_retry_budget_and_external_identity_survive_fresh_sessions(stores):
    app, a, b, user = stores
    shop, order = uuid4(), uuid4()
    source = links.Source(a, "baemin", "42", shop, date(2026, 1, 1))
    link = links.Link(source, order, 1)

    def restart(seconds=0):
        return RestartStore(
            app,
            a,
            user,
            AT + timedelta(seconds=360 + seconds),
            origin=AT,
            routes={(a, order): Fulfillment(a, order, 1, "delivery", "platform", source)},
            tickets={(a, order): Ticket(a, order, 3, "baking", due=360)},
            confirmed=(link,),
            enabled={(a, "baemin")},
            outcome="not_delivered",
            jitter=0,
        )

    links.receive(restart(), source, 1, "register")
    app.dispose()
    links.receive(restart(), source, 1, "register")
    assert restart().pending() == [link]
    cmd = Request(a, order, 1, 3, "timer")
    answer = notify(restart(), cmd, "first")
    assert answer.status == "retry"
    for n, seconds in enumerate([1, 3, 7], 1):
        app.dispose()
        req = replace(cmd, action="retry", attempt=n)
        answer = notify(restart(seconds), req, str(n))
        assert len(answer.attempts) == n + 1
        assert answer == notify(restart(seconds), req, str(n))
    assert answer.status == "manual"
    with pytest.raises(BusinessRejected):
        notify(restart(40), replace(cmd, action="retry", attempt=4), "fifth")
    assert not RestartStore(app, b, user, AT).pending()


def test_cross_store_rls_and_fault_before_commit_leave_no_half_event(stores):
    app, a, b, user = stores
    host = RestartStore(app, a, user, AT, cutoff=time(4))
    with host.transaction(a, user, "seed") as tx:
        tx.enqueue((a, "preserved"))
    with pytest.raises(RuntimeError, match="after write"):
        with host.transaction(a, user, "test") as tx:
            assert (
                tx.conn.execute(text("UPDATE hs_restart.state SET checkpoint = NULL")).rowcount == 1
            )
            tx.enqueue((a, "dropped"))
            raise RuntimeError("after write")
    assert host.pending() == [(a, "preserved")]
    with pytest.raises(DBAPIError) as exc:
        with host.transaction(a, user, "test") as tx:
            tx.conn.execute(text("INSERT INTO hs_restart.state(store_id) VALUES (:b)"), {"b": b})
    assert exc.value.orig.sqlstate == "42501"
    assert "row-level security" in str(exc.value.orig)
    other = RestartStore(app, b, user, AT)
    with other.transaction(b, user, "seed") as tx:
        tx.enqueue((b, "other"))
    for source, target in ((a, b), (b, a)):
        with RestartStore(app, source, user, AT).transaction(source, user, "check") as tx:
            assert tx.conn.execute(
                text("SELECT store_id FROM hs_restart.state")
            ).scalars().all() == [source]
            assert (
                tx.conn.execute(
                    text("UPDATE hs_restart.state SET checkpoint=NULL WHERE store_id=:target"),
                    dict(target=target),
                ).rowcount
                == 0
            )
    assert host.pending() == [(a, "preserved")]
    assert other.pending() == [(b, "other")]


def test_trace_replay_and_restore_respect_withdrawal_and_expiration(stores):
    from restaurant.workflows.trace_lifetime import TraceBook

    app, a, b, user = stores
    ref = uuid4()

    def reopen(store=a, now=AT):
        return TraceBook(RestartStore(app, store, user, now), 4)

    for store in [a, b]:
        trace = reopen(store)
        assert not trace.collect(ref, {"count": 3, "raw": "no"}, AT + timedelta(days=30))
        assert trace.collect(ref, {"count": 3}, AT + timedelta(days=30))
        assert trace.replay(unavailable=True) == 0
        app.dispose()
        assert reopen(store).replay() == 1
        trace.backup()
    reopen().withdraw()
    app.dispose()
    reopen().restore()
    assert not reopen().results()
    assert reopen(b).results() == {ref: 3}
    reopen(b, AT + timedelta(days=30)).restore()
    assert not reopen(b).results()


def test_device_attempt_is_not_reprinted_after_crash_and_cas_race(stores):
    from restaurant.workflows.virtual_device import Action, DeviceQueue, DeviceResult

    from tests.db01.restart_store import Copies

    app, a, b, user = stores
    device, copy = uuid4(), uuid4()

    def reopen(store=a):
        return DeviceQueue(store, user, Copies(RestartStore(app, store, user, AT), {(a, copy)}))

    q = reopen()
    q.run(Action("register", device), key="register")
    q.run(Action("queue", device, copy), key="enqueue")
    with ThreadPoolExecutor(2) as pool:
        refs = list(pool.map(lambda _: reopen().bind(device).reserve(), range(2)))
    assert refs.count(None) == 1
    app.dispose()
    assert reopen().bind(device).reserve() is None
    attempt = reopen().progress(copy).attempt
    assert attempt is not None
    with pytest.raises(PermissionError):
        reopen(b).progress(copy)
    reopen().bind(device).report(DeviceResult(copy, "printed"))
    app.dispose()
    assert reopen().progress(copy).status == "printed"
    assert reopen().progress(copy).attempt == attempt


def test_price_grant_and_recipe_revision_survive_reconnect(stores):
    from restaurant.inventory.public import Ingredient, Recipe, Selection
    from restaurant.shared.money import Money
    from restaurant.workflows import pizza_batch as batch
    from restaurant.workflows.recipe_book import freeze, publish

    app, a, b, user = stores
    ref, side = uuid4(), uuid4()

    def restart(store=a):
        return RestartStore(app, store, user, AT)

    price = batch.Price(a, ref, "pizza", "store", "L", 1, Money.won(21000))
    with restart().transaction(a, user, "seed") as tx:
        tx.save(a, "price", ref, price)
        tx.save(a, "price", side, replace(price, ref=side, kind="side"))
    with pytest.raises(BusinessRejected):
        batch.preview(restart(), (ref, side), Money.won(1000))
    plan = batch.preview(restart(), (ref,), Money.won(1000))
    with pytest.raises(PermissionError):
        batch.apply_prices(restart(), plan, "raise")
    with restart().transaction(a, user, "grant") as tx:
        tx.save(a, "price-approval", user, batch.Approval(plan, AT + timedelta(seconds=60)))
    first = batch.apply_prices(restart(), plan, "raise")
    assert first.after[0].price == Money.won(22000)
    app.dispose()
    assert batch.apply_prices(restart(), plan, "raise") == first
    with pytest.raises(PermissionError):
        batch.apply_prices(restart(b), plan, "raise")
    with pytest.raises(PermissionError):
        batch.apply_prices(restart(), plan, "repeat")
    original = Recipe(a, "synthetic-L", 1, (Ingredient("합성", "g", 100),))
    publish(restart(), original, "recipe")
    selected = Selection(a, uuid4(), ((original.variant, 1, 2),))
    assert freeze(restart(), selected, "pin").ingredients[0].quantity == 200
    publish(
        restart(),
        replace(original, version=2, ingredients=(Ingredient("합성", "g", 90),)),
        "second",
    )
    app.dispose()
    assert freeze(restart(), selected, "check").ingredients[0].quantity == 200
    with pytest.raises(BusinessRejected):
        publish(restart(), Recipe(a, "unknown", 1, (Ingredient("기타", "통", 1),)), "no-conversion")
