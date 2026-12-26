"""Memory-only cross-module races. The same order UUID is present in both stores."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, Role
from restaurant.inventory.public import Ingredient, Recipe, Selection, stock
from restaurant.orders.public import (
    Addition,
    Bill,
    Cancel,
    CancelPolicy,
    Confirmation,
    Edit,
    Revision,
    calculate,
)
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.shared.money import Money
from restaurant.workflows.order_changes import Sale, change, preview_change, start_cooking
from restaurant.workflows.recipe_book import freeze, publish
from restaurant.workflows.stock_events import consume_event
from restaurant.workflows.ticket import Ticket

from fixtures.atomic import Store

A, B, U, ORDER, PIZZA, PASTA, REF = (UUID(int=i) for i in range(1, 8))
AT = datetime(2026, 1, 1, 3, tzinfo=UTC)
DAY = AT.date()
HALVE = Edit(A, ORDER, 1, (1,), (), 7000)
CANCEL = Cancel(A, ORDER, 1, (1,), "mistake")
COLLECT = Confirmation(
    A, ORDER, REF, 1, DAY, "cash", Money.won(7000), True, displayed_total=Money.won(14000)
)


def ctx(store):
    return SimpleNamespace(store_id=store, user=AuthenticatedUser(U), role=Role.OWNER)


def menu(name, price):
    return dict(name=name, price=Money.won(price), sale_status="on_sale", groups=[], version=1)


def approve(db, edit):
    preview = preview_change(ctx(edit.store), db.session(edit.store, U), edit)
    db.settings["edit_approvals"][edit.store, U, edit] = preview


def mark(db, store, kind, seq, revision):
    event = stock.Event(store, ORDER, UUID(int=10 * revision + seq), seq, kind, revision)
    db.settings["committed"][store, event.event] = event
    return event


def setup_store():
    db = Store(
        {(A, U), (B, U)},
        AT,
        origin=AT,
        pizza={},
        committed={},
        opening={},
        catalog={},
        variants={},
        edit_approvals={},
        cancel_approvals=set(),
        collectors=set(),
        cooks={(A, U), (B, U)},
    )
    for store in (A, B):
        session = db.session(store, U)
        db.settings["catalog"][store] = {PIZZA: menu("pizza", 9000), PASTA: menu("pasta", 8000)}
        for menu_id, name, material in ((PIZZA, "L", "도우"), (PASTA, "S", "면")):
            db.settings["variants"][store, menu_id, ()] = (name, 1)
            db.settings["pizza"][store, menu_id] = menu_id == PIZZA
            publish(session, Recipe(store, name, 1, (Ingredient(material, "개", 1),)), name)
            db.settings["opening"][store, material, "개"] = 5
        db.settings["collectors"].add((store, U))
        db.settings["cancel_approvals"].add((store, U, replace(CANCEL, store=store)))
        snap = calculate(
            ctx(store), [dict(menu_item_id=str(PIZZA), quantity=2)], {PIZZA: menu("pizza", 7000)}
        )
        plan = Selection(store, ORDER, (("L", 1, 2),))
        db.save(
            store,
            "sale",
            ORDER,
            Sale(Revision(ORDER, 42, 1, snap), Bill(store, ORDER, DAY, snap.total), plan),
        )
        db.save(store, "ticket", ORDER, Ticket(store, ORDER, 1, "waiting"))
        freeze(session, plan, "freeze")
        consume_event(session, mark(db, store, "accept", 1, 1), "accept")
        approve(db, replace(HALVE, store=store))
    return db


def apply(db, command, key="same", store=A):
    return change(
        ctx(store),
        db.session(store, U),
        command,
        key=key,
        policy=CancelPolicy(frozenset({"mistake"}), "order_day"),
        today=DAY,
    )


def reserved(db, store=A, kind="도우"):
    return db.load(store, "balance", (kind, "개")).reserved


@pytest.mark.parametrize("first", [HALVE, CANCEL])
def test_edit_and_cancel_advance_bill_and_reservation_once_and_preserve_original(first):
    db = setup_store()
    assert apply(db, first) == apply(db, first)
    assert reserved(db) == 1 and reserved(db, B) == 2
    sale = db.load(A, "sale", ORDER)
    assert sale.bill.total == sale.order.snapshot.total == Money.won(7000)
    assert sale.order.version == sale.bill.version == 2
    assert db.load(A, "sale-history", (ORDER, 1)).order.snapshot.total == Money.won(14000)
    assert db.load(A, "requirements-history", (ORDER, 1)).ingredients[0].quantity == 2
    with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
        apply(db, COLLECT)
    with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
        apply(db, first, key="stale")
    # Add a second pizza at the new price. The original keeps its recipe and price.
    publish(db.session(A, U), Recipe(A, "L", 2, (Ingredient("도우", "개", 2),)), "new")
    db.settings["variants"][A, PIZZA, ()] = ("L", 2)
    add = Edit(A, ORDER, 2, (1,), (Addition(PIZZA, 1),), 16000)
    approve(db, add)
    result = apply(db, add, key="add")
    assert result.snapshot.total.amount == 16000
    assert reserved(db) == 3
    assert apply(db, first) == apply(db, first) and reserved(db) == 3
    assert db.load(A, "requirements", ORDER).selection.lines == (("L", 1, 1), ("L", 2, 1))
    session = db.session(A, U)
    for revision in (1, 2, 4):
        with pytest.raises(BusinessRejected, match="REVISION"):
            start_cooking(session, mark(db, A, "start", 2, revision), f"start-{revision}")
    current = mark(db, A, "start", 2, 3)
    assert start_cooking(session, current, "start") == start_cooking(session, current, "retry")
    assert db.load(A, "ticket", ORDER).state == "cooking"
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, 3)
    assert reserved(db, B) == 2


def test_failed_replacement_is_atomic_and_retries_with_the_same_command():
    db = setup_store()
    swap = Edit(A, ORDER, 1, (0,), (Addition(PASTA, 1),), 8000)
    approve(db, swap)
    before = db.rows.copy(), db.events.copy()
    save = db.save

    def fail(store, kind, ref, value):
        save(store, kind, ref, value)
        if kind == "sale":
            raise BusinessRejected("SIMULATED")

    db.save = fail
    with pytest.raises(BusinessRejected, match="SIMULATED"):
        apply(db, swap)
    assert (db.rows, db.events) == before
    with pytest.raises(KeyReused):
        apply(db, HALVE)
    db.save = save
    assert apply(db, swap) == apply(db, swap)
    assert reserved(db) == 0 and reserved(db, kind="면") == 1
    assert db.load(A, "ticket", ORDER).requires_oven is False
    assert reserved(db, B) == 2
    with pytest.raises(PermissionError):
        apply(db, swap, store=B)


@pytest.mark.parametrize("amount", [7000, 14000])
def test_collection_serializes_against_edits_and_cancellation(amount):
    db = setup_store()
    receipt = replace(COLLECT, amount=Money.won(amount))
    assert apply(db, receipt) == apply(db, receipt)
    for command in (HALVE, CANCEL):
        with pytest.raises(BusinessRejected, match="PAID"):
            apply(db, command)
    assert reserved(db) == 2
    assert apply(db, replace(HALVE, store=B), store=B).version == 2


@pytest.mark.parametrize("operation", [HALVE, CANCEL])
@pytest.mark.parametrize("rival", ["start", "collect"])
def test_racing_kitchen_or_cash_and_order_change_has_only_one_winner(operation, rival):
    db = setup_store()
    start = mark(db, A, "start", 2, 1)

    ready = Barrier(2, timeout=5)

    def run(action):
        ready.wait()
        try:
            if action == "order":
                apply(db, operation)
            elif action == "collect":
                apply(db, COLLECT)
            else:
                start_cooking(db.session(A, U), start, "start")
            return action
        except BusinessRejected as error:
            assert error.code in {"KITCHEN", "PAID", "VERSION_CONFLICT", "REVISION"}
            return None

    with ThreadPoolExecutor(2) as workers:
        won = [v for v in workers.map(run, (rival, "order")) if v]
    assert len(won) == 1
    sale = db.load(A, "sale", ORDER)
    assert sale.bill.total == sale.order.snapshot.total
    assert reserved(db) == {"start": 0, "collect": 2, "order": 1}[won[0]]


def test_missing_stale_or_foreign_evidence_never_changes_the_order():
    for key, value in (
        ("ticket", None),
        ("ticket", Ticket(A, ORDER, 2, "cooking")),
        ("ticket", Ticket(A, ORDER, 2, "waiting")),
        ("ticket", Ticket(B, ORDER, 1, "waiting")),
        ("sale", None),
    ):
        db = setup_store()
        db.save(A, key, ORDER, value)
        before = db.rows.copy()
        with pytest.raises((BusinessRejected, PermissionError)):
            apply(db, HALVE)
        assert db.rows == before


def test_incomplete_reservation_or_unapproved_amount_never_changes_sale_or_stock():
    for case in ("pinned", "mapping", "approval", "balance", "ledger", "history", "pizza"):
        db = setup_store()
        command = HALVE
        if case == "pinned":
            db.save(A, "requirements", ORDER, None)
        elif case == "mapping":
            del db.settings["variants"][A, PIZZA, ()]
            command = Edit(A, ORDER, 1, (1,), (Addition(PIZZA, 1),), 16000)
            approve(db, command)
        elif case == "pizza":
            del db.settings["pizza"][A, PIZZA]
        elif case == "approval":
            command = replace(HALVE, confirmed=None)
        elif case == "balance":
            db.save(A, "balance", ("도우", "개"), stock.Balance(5, 1, 0))
        elif case == "history":
            db.save(A, "requirements-history", (ORDER, 1), None)
        else:
            sale = db.load(A, "sale", ORDER)
            db.save(A, "sale", ORDER, replace(sale, bill=replace(sale.bill, version=2)))
        before = db.rows.copy()
        with pytest.raises(BusinessRejected):
            apply(db, command)
        assert db.rows == before


def test_edited_amount_is_collectible_once_and_forbids_any_later_repricing():
    db = setup_store()
    apply(db, HALVE)
    with pytest.raises(BusinessRejected, match="AMOUNT_MISMATCH"):
        apply(db, replace(COLLECT, version=2, amount=Money.won(14000)), key="old-total")
    bill = apply(db, replace(COLLECT, version=2, displayed_total=Money.won(7000)))
    assert bill.total == bill.entries[0].amount == Money.won(7000)
    with pytest.raises(BusinessRejected, match="PAID"):
        apply(db, Edit(A, ORDER, 2, (1,), (Addition(PIZZA, 1),), 16000), key="new")
    assert reserved(db) == 1


def test_refreshed_version_cannot_convert_a_stale_display_into_a_partial_collection():
    db = setup_store()
    swap = Edit(A, ORDER, 1, (1,), (Addition(PIZZA, 1),), 16000)
    approve(db, swap)
    assert apply(db, swap).snapshot.total == Money.won(16000)
    stale = replace(COLLECT, version=2, amount=Money.won(14000))
    before = db.rows.copy()
    with pytest.raises(BusinessRejected, match="AMOUNT_MISMATCH"):
        apply(db, stale)
    assert db.rows == before
    confirmed = replace(stale, displayed_total=Money.won(16000))
    with pytest.raises(KeyReused):
        apply(db, confirmed)
    first = apply(db, confirmed, "reviewed")
    assert first == apply(db, confirmed, "reviewed")
    assert first.entries == (confirmed,)
    from restaurant.workflows.order_changes import read_collection

    ledger = read_collection(ctx(A), db.session(A, U), ORDER)
    assert (ledger.version, ledger.total, ledger.outstanding) == (3, Money.won(16000), 2000)
    assert read_collection(ctx(B), db.session(B, U), ORDER).status == "unpaid"
    with pytest.raises(PermissionError):
        read_collection(ctx(B), db.session(A, U), ORDER)
    db.grants.remove((A, U))
    with pytest.raises(PermissionError):
        apply(db, confirmed, "reviewed")
    with pytest.raises(PermissionError):
        read_collection(ctx(A), db.session(A, U), ORDER)


@pytest.mark.parametrize("change_menu", ["revision", "option"])
def test_approval_detects_same_total_drift_and_replay_keeps_the_old_options(change_menu):
    db = setup_store()
    option = UUID(int=88)
    group = dict(
        id=str(UUID(int=89)),
        name="toppings",
        price_rule="sum",
        min_select=0,
        max_select=1,
        options=[
            dict(
                id=str(option),
                name="cheese",
                max_quantity=1,
                sale_status="on_sale",
                price_delta=Money.won(1000).to_contract(),
            )
        ],
    )
    db.settings["variants"][A, PIZZA, ((option, 1),)] = ("L", 1)
    catalog = db.settings["catalog"][A]
    catalog[PIZZA] = dict(menu("pizza", 9000), version=4, groups=[group])
    edit = Edit(A, ORDER, 1, (1,), (Addition(PIZZA, 1, ((str(option), 1),)),), 17000)
    approve(db, edit)
    if change_menu == "revision":
        catalog[PIZZA]["version"] += 1
    else:
        catalog[PIZZA]["price"] = Money.won(9500)
        group["options"][0]["price_delta"] = Money.won(500).to_contract()
    before = db.rows.copy()
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        apply(db, edit)
    assert db.rows == before
    approve(db, edit)
    accepted = apply(db, edit)
    original, new = accepted.snapshot.items
    assert original.unit_price.amount == 7000 and new.unit_price.amount == 10000
    catalog[PIZZA]["sale_status"] = "sold_out"
    group["options"][0]["name"] = "renamed"
    db.settings["edit_approvals"].clear()
    assert apply(db, edit) == accepted
    assert new.options[0].name == "cheese"
    assert db.load(A, "sale-history", (ORDER, 1)).order.snapshot.total.amount == 14000


def test_missing_approval_and_full_cancellation_remain_on_hold():
    db = setup_store()
    db.settings["cancel_approvals"].clear()
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        apply(db, CANCEL)
    full = replace(CANCEL, counts=(2,))
    db.settings["cancel_approvals"].add((A, U, full))
    with pytest.raises(BusinessRejected, match="FULL_CANCEL_HOLD"):
        apply(db, full, key="full")
    assert reserved(db) == 2
    assert db.load(A, "sale", ORDER).order.version == 1


def test_cooking_failure_rolls_back_ticket_and_stock_and_retries_once():
    db = setup_store()
    session = db.session(A, U)
    event = mark(db, A, "start", 2, 1)
    original = db.save

    def reject(store, kind, key, value):
        original(store, kind, key, value)
        if kind == "ticket":
            raise BusinessRejected("SIMULATED")

    db.save = reject
    before = db.rows.copy()
    with pytest.raises(BusinessRejected, match="SIMULATED"):
        start_cooking(session, event, "start")
    assert db.rows == before
    db.save = original
    assert start_cooking(session, event, "start") == start_cooking(session, event, "retry")
    assert db.load(A, "ticket", ORDER).state == "cooking" and reserved(db) == 0
    with pytest.raises(BusinessRejected, match="KITCHEN"):
        apply(db, HALVE)


def test_stale_unpaid_ledger_cannot_be_collected():
    db = setup_store()
    sale = db.load(A, "sale", ORDER)
    db.save(A, "sale", ORDER, replace(sale, bill=replace(sale.bill, version=2)))
    with pytest.raises(BusinessRejected, match="STALE_LEDGER"):
        apply(db, replace(COLLECT, version=2))


@pytest.mark.parametrize("count", [1, 2])
def test_kitchen_consumes_the_edited_quantity_and_rejects_delayed_or_unconfirmed_start(count):
    db = setup_store()
    apply(db, HALVE)
    if count == 2:
        increase = Edit(A, ORDER, 2, (1,), (Addition(PIZZA, 1),), 16000)
        approve(db, increase)
        apply(db, increase, key="increase")
    session = db.session(A, U)
    assert reserved(db) == count
    with pytest.raises(BusinessRejected, match="REVISION"):
        start_cooking(session, mark(db, A, "start", 2, 1), "v1")
    event = stock.Event(A, ORDER, UUID(int=777), 2, "start", count + 1)
    with pytest.raises(BusinessRejected, match="UNCONFIRMED"):
        start_cooking(session, event, "new")
    db.settings["committed"][A, event.event] = event
    assert start_cooking(session, event, "new") == start_cooking(session, event, "again")
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, count)


def test_increased_reservation_warns_once_without_blocking_or_marking_sold_out():
    db = setup_store()
    db.save(A, "balance", ("도우", "개"), stock.Balance(2, 2, 0))
    more = Edit(A, ORDER, 1, (2,), (Addition(PIZZA, 1),), 23000)
    approve(db, more)
    assert apply(db, more) == apply(db, more)
    assert reserved(db) == 3
    plan = db.load(A, "requirements", ORDER)
    assert plan.shortages == (Ingredient("도우", "개", 1),)
    assert db.load(A, "requirements-history", (ORDER, 2)) == plan
    assert db.settings["catalog"][A][PIZZA]["sale_status"] == "on_sale"
    smaller = Edit(A, ORDER, 2, (2, 0), (), 14000)
    approve(db, smaller)
    apply(db, smaller, "smaller")
    assert db.load(A, "requirements", ORDER).shortages == ()
    assert reserved(db) == 2


@pytest.mark.parametrize("kind", ["start", "cancel"])
def test_stock_only_consumer_cannot_bypass_order_workflow(kind):
    db = setup_store()
    session = db.session(A, U)
    db.settings["cooks"].clear()
    event = mark(db, A, kind, 2, 1)
    before = db.rows.copy()
    with pytest.raises(PermissionError):
        consume_event(session, event, "direct")
    assert db.rows == before and reserved(db) == 2
    db.settings["cooks"].add((A, U))
    with pytest.raises(PermissionError):
        consume_event(session, event, "direct")
    assert db.rows == before
    if kind == "start":
        assert start_cooking(session, event, "cook").state == "consumed"
        assert db.load(A, "ticket", ORDER).state == "cooking"


def test_renamed_catalog_variant_does_not_change_the_pinned_recipe():
    db = setup_store()
    db.settings["variants"][A, PIZZA, ()] = ("renamed", 2)
    apply(db, HALVE)
    start_cooking(db.session(A, U), mark(db, A, "start", 2, 2), "cook")
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, 1)


def test_kitchen_grant_required_before_start_and_before_replay():
    db = setup_store()
    event = mark(db, A, "start", 2, 1)
    before = db.rows.copy()
    db.settings["cooks"] = {(B, U)}
    with pytest.raises(PermissionError):
        start_cooking(db.session(A, U), event, "cook")
    assert db.rows == before
    db.settings["cooks"].add((A, U))
    start_cooking(db.session(A, U), event, "cook")
    db.settings["cooks"].clear()
    with pytest.raises(PermissionError):
        start_cooking(db.session(A, U), event, "cook")


@pytest.mark.parametrize("increase", [True, False])
def test_only_incremental_deficit_is_attributed_to_revision(increase):
    db = setup_store()
    other = {k: v for k, v in db.rows.items() if k[0] == B}
    # Two of seven reservations belong to this order. The store is already short by five.
    db.save(A, "balance", ("도우", "개"), stock.Balance(2, 7, 0))
    more = Edit(A, ORDER, 1, (2,), (Addition(PIZZA, 1),), 23000)
    approve(db, more)
    apply(db, more if increase else HALVE)
    plan = db.load(A, "requirements", ORDER)
    assert plan.shortages == ((Ingredient("도우", "개", 1),) if increase else ())
    assert db.load(A, "requirements-history", (ORDER, 2)) == plan
    event = mark(db, A, "start", 2, 2)
    session = db.session(A, U)
    started = start_cooking(session, event, "cook")
    assert started == start_cooking(session, event, "again")
    consumed = 3 if increase else 1
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(2, 5, consumed)
    assert started.shortages == (Ingredient("도우", "개", 3 + consumed),)
    assert db.load(A, "ticket", ORDER).state == "cooking"
    assert {k: v for k, v in db.rows.items() if k[0] == B} == other
