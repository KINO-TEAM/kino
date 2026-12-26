from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from uuid import UUID

import pytest
from restaurant.inventory.public import Ingredient, Recipe, Selection, revise_reservation, stock
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.recipe_book import freeze, publish
from restaurant.workflows.stock_events import consume_event

from fixtures.atomic import Store

A, B, ACTOR, ORDER, ACCEPT, START, CANCEL = (UUID(int=n) for n in range(1, 8))


def prepare():
    db = Store({(A, ACTOR), (B, ACTOR)}, datetime(2026, 1, 1, tzinfo=UTC), committed={}, opening={})
    for store in (A, B):
        s = db.session(store, ACTOR)
        publish(
            s,
            Recipe(store, "L", 1, (Ingredient("도우", "개", 1), Ingredient("치즈", "g", 100))),
            "publish",
        )
        freeze(s, Selection(store, ORDER, (("L", 1, 2),)), "freeze")
        db.settings["opening"][store, "도우", "개"] = 5
        db.settings["opening"][store, "치즈", "g"] = 150
    return db


def mark(db, store, event, seq, kind):
    item = stock.Event(store, ORDER, event, seq, kind)
    db.settings["committed"][store, event] = item
    return item


def test_start_keeps_reservations_and_mid_cook_cancel_holds_them_for_waste_review():
    db = prepare()
    for store in (A, B):
        session = db.session(store, ACTOR)
        accepted = mark(db, store, ACCEPT, 1, "accept")
        started = mark(db, store, START, 2, "start")
        cancelled = mark(db, store, CANCEL, 3, "cancel")
        with pytest.raises(PermissionError):
            consume_event(db.session(B if store == A else A, ACTOR), accepted, "first")
        with pytest.raises(BusinessRejected, match="SEQUENCE"):
            consume_event(session, started, "early")
        reserved = consume_event(session, accepted, "first")
        assert reserved.shortages == (Ingredient("치즈", "g", 50),)
        assert reserved.state == "reserved"
        assert db.load(store, "balance", ("치즈", "g")) == stock.Balance(150, 200, 0)
        with pytest.raises(KeyReused):
            consume_event(session, started, "first")
        with ThreadPoolExecutor(3) as pool:
            results = list(
                pool.map(partial(consume_event, session, started), ["early", "early", "other"])
            )
        assert results[0] == results[1] == results[2]
        assert results[0].state == "reserved"
        assert db.load(store, "balance", ("도우", "개")) == stock.Balance(5, 2, 0)
        before = db.load(store, "balance", ("치즈", "g"))
        assert before == stock.Balance(150, 200, 0)
        assert consume_event(session, cancelled, "cancel").state == "waste_review"
        assert consume_event(session, accepted, "first") == reserved
        assert db.load(store, "balance", ("치즈", "g")) == before
    assert len([k for k in db.rows if k[1] == "stock-event"]) == 6


def test_cancel_before_cooking_releases_reservation_only():
    db = prepare()
    s = db.session(A, ACTOR)
    consume_event(s, mark(db, A, ACCEPT, 1, "accept"), "a")
    assert consume_event(s, mark(db, A, CANCEL, 2, "cancel"), "b").state == "released"
    assert db.load(A, "balance", ("치즈", "g")) == stock.Balance(150, 0, 0)
    with pytest.raises(BusinessRejected):
        consume_event(s, mark(db, A, START, 3, "start"), "late")


def test_missing_stock_rolls_back_and_uncommitted_or_changed_input_is_refused():
    db = prepare()
    s = db.session(A, ACTOR)
    cmd = stock.Event(A, ORDER, ACCEPT, 1, "accept")
    with pytest.raises(BusinessRejected):
        consume_event(s, cmd, "test")
    mark(db, A, ACCEPT, 1, "accept")
    del db.settings["opening"][A, "치즈", "g"]
    with pytest.raises(BusinessRejected, match="MISSING_STOCK"):
        consume_event(s, cmd, "test")
    assert db.load(A, "balance", ("도우", "개")) is None
    db.settings["opening"][A, "치즈", "g"] = 500
    assert not consume_event(s, cmd, "test").shortages
    with pytest.raises(BusinessRejected):
        consume_event(s, replace(cmd, kind="start"), "tamper")


def test_releasing_one_order_cannot_free_another_orders_reservation():
    db = prepare()
    s = db.session(A, ACTOR)
    other = UUID(int=30)
    freeze(s, Selection(A, other, (("L", 1, 1),)), "more")
    second = stock.Event(A, other, UUID(int=31), 1, "accept")
    db.settings["committed"][A, second.event] = second
    consume_event(s, mark(db, A, ACCEPT, 1, "accept"), "first")
    consume_event(s, second, "second")
    consume_event(s, mark(db, A, CANCEL, 2, "cancel"), "cancel")
    assert db.load(A, "balance", ("치즈", "g")) == stock.Balance(150, 100, 0)
    assert db.load(A, "balance", ("도우", "개")).available == 4


def test_start_rejects_an_order_revision_not_covered_by_the_reservation():
    db = prepare()
    s = db.session(A, ACTOR)
    consume_event(s, mark(db, A, ACCEPT, 1, "accept"), "accept")
    stale = stock.Event(A, ORDER, START, 2, "start", revision=2)
    db.settings["committed"][A, START] = stale
    with pytest.raises(BusinessRejected, match="REVISION"):
        consume_event(s, stale, "start")
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 2, 0)


def test_only_added_deficit_is_queued_once_per_store_despite_event_redelivery():
    db = prepare()
    for store in (A, B):
        s = db.session(store, ACTOR)
        db.save(store, "balance", ("치즈", "g"), stock.Balance(150, 180, 0))
        accepted = mark(db, store, ACCEPT, 1, "accept")
        started = mark(db, store, START, 2, "start")
        cancelled = mark(db, store, CANCEL, 3, "cancel")
        first = consume_event(s, accepted, "accept")
        cooked = consume_event(s, started, "start")
        assert cooked.shortages == (Ingredient("치즈", "g", 230),)
        assert consume_event(s, cancelled, "cancel").state == "waste_review"
        for key in ("accept", "redelivered"):
            assert consume_event(s, accepted, key) == first
        assert consume_event(s, started, "redelivered-start") == cooked
        assert db.load(store, "balance", ("치즈", "g")) == stock.Balance(150, 380, 0)

    assert [(n.store, n.order, n.revision, n.shortages) for n in db.events] == [
        (store, ORDER, 1, (Ingredient("치즈", "g", 200),)) for store in (A, B)
    ]


@pytest.mark.parametrize("kind", ["accept", "start", "cancel"])
def test_every_stock_transition_requires_its_pinned_history(kind):
    db = prepare()
    session = db.session(A, ACTOR)
    if kind != "accept":
        consume_event(session, mark(db, A, ACCEPT, 1, "accept"), "accept")
    db.save(A, "requirements-history", (ORDER, 1), None)
    cmd = mark(db, A, START, 1 if kind == "accept" else 2, kind)
    before = db.rows.copy(), db.events.copy()
    with pytest.raises(BusinessRejected, match="REVISION"):
        consume_event(session, cmd, "missing")
    assert (db.rows, db.events) == before


@pytest.mark.parametrize("kind", ["start", "cancel"])
def test_new_plan_without_rebalancing_cannot_spend_another_orders_reservation(kind):
    db = prepare()
    session = db.session(A, ACTOR)
    consume_event(session, mark(db, A, ACCEPT, 1, "accept"), "accept")
    # The store has enough reserved in aggregate, but this order only reserved two.
    db.save(A, "balance", ("도우", "개"), stock.Balance(5, 4, 0))
    db.save(A, "balance", ("치즈", "g"), stock.Balance(150, 400, 0))
    current = db.load(A, "requirements", ORDER)
    unreserved = replace(
        current,
        selection=Selection(A, ORDER, (("L", 1, 3),), revision=2),
        ingredients=(Ingredient("도우", "개", 3), Ingredient("치즈", "g", 300)),
    )
    db.save(A, "requirements", ORDER, unreserved)
    db.save(A, "requirements-history", (ORDER, 2), unreserved)
    cmd = stock.Event(A, ORDER, START, 2, kind, revision=2)
    db.settings["committed"][A, START] = cmd
    before = db.rows.copy(), db.events.copy()
    with pytest.raises(BusinessRejected, match="REVISION"):
        consume_event(session, cmd, "unreserved")
    assert (db.rows, db.events) == before


def test_revision_alert_and_reservation_roll_back_together_and_start_keeps_final_amount():
    db = prepare()
    session = db.session(A, ACTOR)
    consume_event(session, mark(db, A, ACCEPT, 1, "accept"), "accept")
    more = Selection(A, ORDER, (("L", 1, 3),), revision=2)
    before = db.rows.copy(), db.events.copy()
    with pytest.raises(BusinessRejected, match="SIMULATED"):
        with session.transaction(A, ACTOR, "edit") as tx:
            revise_reservation(tx, more)
            raise BusinessRejected("SIMULATED")
    assert (db.rows, db.events) == before
    with session.transaction(A, ACTOR, "edit") as tx:
        changed = revise_reservation(tx, more)
    assert changed.shortages == (Ingredient("치즈", "g", 100),)
    assert db.load(A, "balance", ("치즈", "g")) == stock.Balance(150, 300, 0)
    with session.transaction(A, ACTOR, "edit") as tx:
        smaller = revise_reservation(tx, Selection(A, ORDER, (("L", 1, 1),), revision=3))
    assert smaller.shortages == ()
    cmd = stock.Event(A, ORDER, START, 2, "start", revision=3)
    db.settings["committed"][A, START] = cmd
    assert consume_event(session, cmd, "cook") == consume_event(session, cmd, "retry")
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 1, 0)
    assert db.load(A, "balance", ("치즈", "g")) == stock.Balance(150, 100, 0)
    with pytest.raises(BusinessRejected, match="KITCHEN"):
        with session.transaction(A, ACTOR, "edit") as tx:
            revise_reservation(tx, replace(more, revision=4))
    assert [(n.revision, n.shortages) for n in db.events] == [
        (1, (Ingredient("치즈", "g", 50),)),
        (2, changed.shortages),
    ]


def test_retained_lines_use_their_pinned_package_yield_while_new_lines_use_the_new_version():
    db = prepare()
    session = db.session(A, ACTOR)
    order = UUID(int=90)
    recipe = Recipe(A, "side", 1, (Ingredient("치즈", "봉", 2),))
    db.settings["conversions"] = {(A, "치즈", "봉"): ("g", 11)}
    publish(session, recipe, "old")
    first = freeze(session, Selection(A, order, (("side", 1, 2),)), "side")
    accepted = stock.Event(A, order, ACCEPT, 1, "accept")
    db.settings["committed"][A, ACCEPT] = accepted
    consume_event(session, accepted, "accept")
    db.settings["conversions"][A, "치즈", "봉"] = ("g", 17)
    publish(session, replace(recipe, version=2), "new")
    db.settings["conversions"].clear()
    # Retiring the old catalog entry cannot change the accepted line.
    db.save(A, "recipe", ("side", 1), None)
    mixed = Selection(A, order, (("side", 1, 1), ("side", 2, 1)), revision=2)
    with session.transaction(A, ACTOR, "edit") as tx:
        updated = revise_reservation(tx, mixed)
    assert first.ingredients == (Ingredient("치즈", "g", 44),)
    assert updated.ingredients == (Ingredient("치즈", "g", 56),)
    assert db.load(A, "balance", ("치즈", "g")) == stock.Balance(150, 56, 0)
    with pytest.raises(BusinessRejected, match="MISSING_RECIPE"):
        freeze(session, Selection(A, UUID(int=91), (("side", 1, 1),)), "unavailable")


@pytest.mark.parametrize("lines", [(("L", 1, 3),), (("L", 1, 2), ("L", 1, 1))])
def test_retired_recipe_cannot_supply_more_than_the_pinned_quantity(lines):
    db = prepare()
    session = db.session(A, ACTOR)
    consume_event(session, mark(db, A, ACCEPT, 1, "accept"), "accept")
    db.save(A, "recipe", ("L", 1), None)
    before = db.rows.copy(), db.events.copy()
    with pytest.raises(BusinessRejected, match="MISSING_RECIPE"):
        with session.transaction(A, ACTOR, "edit") as tx:
            revise_reservation(tx, Selection(A, ORDER, lines, revision=2))
    assert (db.rows, db.events) == before


def test_changed_recipe_evidence_cannot_alter_a_retained_lines_requirements():
    db = prepare()
    session = db.session(A, ACTOR)
    consume_event(session, mark(db, A, ACCEPT, 1, "accept"), "accept")
    wrong = Recipe(A, "L", 1, (Ingredient("도우", "개", 7),))
    db.save(A, "requirements-recipes", (ORDER, 1), (wrong,))
    before = db.rows.copy(), db.events.copy()
    with pytest.raises(BusinessRejected, match="REVISION"):
        with session.transaction(A, ACTOR, "edit") as tx:
            revise_reservation(tx, Selection(A, ORDER, (("L", 1, 1),), revision=2))
    assert (db.rows, db.events) == before


@pytest.mark.parametrize("store", [A, B])
def test_orphan_ticket_cannot_reserve_and_stock_only_cannot_claim_staff_completion(store):
    from restaurant.workflows.ticket import Ticket

    db = prepare()
    session = db.session(store, ACTOR)
    accepted = mark(db, store, ACCEPT, 1, "accept")
    db.save(store, "ticket", ORDER, Ticket(store, ORDER, 1, "waiting"))
    before = db.rows.copy()
    with pytest.raises(BusinessRejected, match="REVISION"):
        consume_event(session, accepted, "orphan")
    assert db.rows == before

    db = prepare()
    session = db.session(store, ACTOR)
    consume_event(session, mark(db, store, ACCEPT, 1, "accept"), "reserve")
    consume_event(session, mark(db, store, START, 2, "start"), "start")
    before = db.rows.copy()
    with pytest.raises(PermissionError):
        consume_event(session, mark(db, store, UUID(int=55), 3, "staff"), "fake")
    assert db.rows == before
