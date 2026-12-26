from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from uuid import UUID

import pytest
from restaurant.inventory.public import Ingredient, Recipe, Selection, stock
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


def test_reserve_then_consume_once_and_do_not_restock_after_cooking():
    db = prepare()
    for store in (A, B):
        session = db.session(store, ACTOR)
        accepted = mark(db, store, ACCEPT, 1, "accept")
        started = mark(db, store, START, 2, "start")
        cancelled = mark(db, store, CANCEL, 3, "cancel")
        with pytest.raises(PermissionError):
            consume_event(db.session(B if store == A else A, ACTOR), accepted, "first")
        with pytest.raises(BusinessRejected):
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
        assert results[0].state == "consumed"
        assert db.load(store, "balance", ("도우", "개")) == stock.Balance(5, 0, 2)
        before = db.load(store, "balance", ("치즈", "g"))
        assert before == stock.Balance(150, 0, 200)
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
