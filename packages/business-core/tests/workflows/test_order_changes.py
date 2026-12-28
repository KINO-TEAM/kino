"""Memory-only cross-module races. The same order UUID is present in both stores."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime, timedelta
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
from restaurant.workflows.order_changes import (
    Sale,
    cancel_reservation,
    change,
    preview_change,
    progress_kitchen,
    start_cooking,
)
from restaurant.workflows.recipe_book import freeze, publish
from restaurant.workflows.stock_events import consume_event
from restaurant.workflows.ticket import Action, Board, Ticket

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


def progress(db, name, *, version=None, revision=None, key=None, store=A, seconds=0):
    if version is None:
        version = db.load(store, "ticket", ORDER).version
    if revision is None:
        revision = db.load(store, "sale", ORDER).order.version
    action = Action(store, ORDER, version, name, seconds, revision=revision)
    return progress_kitchen(db.session(store, U), action, key or name)


def finish_pizza(db):
    assert progress(db, "insert").actual is None
    db.now += timedelta(seconds=60)
    ticket = progress(db, "staff")
    assert ticket.actual == 60 and ticket.state == "done"
    assert db.load(A, "stock-head", ORDER).state == "consumed"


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
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 3, 0)
    finish_pizza(db)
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
    assert reserved(db) == {"start": 2, "collect": 2, "order": 1}[won[0]]
    assert db.load(A, "balance", ("도우", "개")).consumed == 0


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
    receipt = (A, U, "sim.ticket", f"stock-{event.event}")
    with pytest.raises(BusinessRejected, match="SIMULATED"):
        start_cooking(session, event, "start")
    assert db.rows == before and db.prior(receipt) is None
    db.save = original
    assert start_cooking(session, event, "start") == start_cooking(session, event, "retry")
    assert db.load(A, "ticket", ORDER).state == "cooking"
    assert db.prior(receipt) == (
        Action(A, ORDER, 1, "start", revision=1),
        db.load(A, "ticket", ORDER),
    )
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 2, 0)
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
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, count, 0)
    finish_pizza(db)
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


@pytest.mark.parametrize("kind", ["start", "cancel", "staff"])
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
        assert start_cooking(session, event, "cook").state == "reserved"
        assert reserved(db) == 2
        assert db.load(A, "ticket", ORDER).state == "cooking"


def test_renamed_catalog_variant_does_not_change_the_pinned_recipe():
    db = setup_store()
    db.settings["variants"][A, PIZZA, ()] = ("renamed", 2)
    apply(db, HALVE)
    start_cooking(db.session(A, U), mark(db, A, "start", 2, 2), "cook")
    assert reserved(db) == 1
    finish_pizza(db)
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
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(2, 5 + consumed, 0)
    assert started.shortages == (Ingredient("도우", "개", 3 + consumed),)
    assert db.load(A, "ticket", ORDER).state == "cooking"
    finish_pizza(db)
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(2, 5, consumed)
    assert {k: v for k, v in db.rows.items() if k[0] == B} == other


def start(db, revision=1, store=A):
    return start_cooking(db.session(store, U), mark(db, store, "start", 2, revision), "start")


@pytest.mark.parametrize(
    "outcome,follow", [("ok", None), ("lost", "confirmed"), ("failed", "retry")]
)
def test_timer_and_notification_never_spend_stock_and_later_staff_consumes_once(outcome, follow):
    db = setup_store()
    db.settings["outcome"] = outcome
    started = start(db)
    with pytest.raises(BusinessRejected, match="INVALID_TRANSITION"):
        progress(db, "staff", key="early")
    assert progress(db, "insert").due == 360
    assert progress(db, "extend", seconds=60).due == 420
    db.now += timedelta(seconds=360)
    with pytest.raises(BusinessRejected, match="STALE"):
        progress(db, "timer", version=3, key="old")
    with pytest.raises(BusinessRejected, match="INVALID_TRANSITION"):
        progress(db, "timer")
    db.now += timedelta(seconds=60)
    timer = progress(db, "timer")
    assert timer.actual is None and timer.attempts == 1
    if follow:
        db.settings["outcome"] = "ok"
        db.now += timedelta(seconds=2)
        timer = progress(db, follow)
    assert timer.notice == "sent" and timer.actual is None
    assert db.load(A, "stock-head", ORDER) == started
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 2, 0)
    db.now = AT + timedelta(seconds=450)
    done = progress(db, "staff")
    assert done.actual == 450 and done.attempts == timer.attempts
    assert done == db.load(A, "ticket", ORDER)
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, 2)
    head = db.load(A, "stock-head", ORDER)
    assert (head.command.kind, head.command.sequence, head.actual) == ("staff", 3, done.actual)
    assert progress(db, "staff", version=timer.version) == done
    with pytest.raises(KeyReused):
        progress(db, "staff", revision=2, version=timer.version)
    with pytest.raises(BusinessRejected, match="STALE"):
        progress(db, "staff", version=timer.version, key="late")
    with pytest.raises(BusinessRejected, match="INVALID_TRANSITION"):
        progress(db, "staff", key="again")
    assert db.load(A, "stock-head", ORDER) == head
    assert reserved(db, B) == 2


def test_non_pizza_staff_at_zero_is_a_measurement_and_retry_cannot_consume_again():
    db = setup_store()
    swap = Edit(A, ORDER, 1, (0,), (Addition(PASTA, 1),), 8000)
    approve(db, swap)
    apply(db, swap)
    start(db, revision=2)
    assert reserved(db, kind="면") == 1
    db.settings["outcome"] = "failed"
    done = progress(db, "staff")
    assert done.actual == 0 and done.notice == "retry"
    head = db.load(A, "stock-head", ORDER)
    assert head.actual == 0 and head.command.revision == 2
    db.now += timedelta(seconds=2)
    db.settings["outcome"] = "ok"
    assert progress(db, "retry").notice == "sent"
    assert db.load(A, "stock-head", ORDER) == head
    assert db.load(A, "balance", ("면", "개")) == stock.Balance(5, 0, 1)
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, 0)


def test_second_ingredient_shortfall_rolls_back_first_and_retries_the_whole_order():
    db = setup_store()
    mixed = Edit(A, ORDER, 1, (2,), (Addition(PASTA, 1),), 22000)
    approve(db, mixed)
    apply(db, mixed)
    start(db, revision=2)
    baking = progress(db, "insert")
    pasta = db.load(A, "balance", ("면", "개"))
    db.save(A, "balance", ("면", "개"), replace(pasta, reserved=0))
    with pytest.raises(BusinessRejected, match="RESERVATION"):
        progress(db, "staff")
    assert db.load(A, "ticket", ORDER) == baking
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 2, 0)
    db.save(A, "balance", ("면", "개"), pasta)
    assert progress(db, "staff").actual == 0
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, 2)
    assert db.load(A, "balance", ("면", "개")) == stock.Balance(5, 0, 1)


def test_staff_race_serializes_and_authority_is_checked_even_for_replay():
    db = setup_store()
    for store in (A, B):
        start(db, store=store)
        progress(db, "insert", store=store)
    before = db.rows.copy()
    db.settings["cooks"].remove((A, U))
    with pytest.raises(PermissionError):
        progress(db, "staff")
    assert db.rows == before
    db.settings["cooks"].add((A, U))
    barrier = Barrier(3, timeout=5)

    def press(key):
        barrier.wait()
        try:
            return progress(db, "staff", version=3, key=key)
        except BusinessRejected as exc:
            return exc.code

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(press, ("one", "two", "one")))
    done = db.load(A, "ticket", ORDER)
    assert done.state == "done" and done.actual == 0
    assert set(results) == {"STALE", done}
    assert results[0] == results[2]
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, 2)
    assert db.load(B, "balance", ("도우", "개")) == stock.Balance(5, 2, 0)
    assert db.load(B, "ticket", ORDER).actual is None
    winner = "one" if results[0] == done else "two"
    assert progress(db, "staff", version=3, key=winner) == done
    db.settings["cooks"].remove((A, U))
    with pytest.raises(PermissionError):
        progress(db, "staff", version=3, key=winner)
    assert progress(db, "staff", store=B, key=winner).state == "done"


@pytest.mark.parametrize("point", ["ticket", "stock-head", "audit"])
def test_staff_failure_rolls_back_both_sides_and_can_retry(monkeypatch, point):
    db = setup_store()
    start(db)
    progress(db, "insert")
    before = db.rows.copy(), db.events.copy(), db.keys.copy(), db.audit.copy()
    save = db.save

    def fail(store, kind, ref, value):
        save(store, kind, ref, value)
        if kind == point:
            raise BusinessRejected("SIMULATED")

    def fail_audit(*args):
        assert db.load(A, "ticket", ORDER).state == "done"
        assert db.load(A, "stock-head", ORDER).state == "consumed"
        raise OSError("SIMULATED")

    with monkeypatch.context() as patch:
        patch.setattr(db, "save", fail)
        if point == "audit":
            patch.setattr(db, "record", fail_audit)
        with pytest.raises((OSError, BusinessRejected), match="SIMULATED"):
            progress(db, "staff")
    assert (db.rows, db.events) == before[:2]
    if point == "audit":
        assert (db.keys, db.audit) == before[2:]
    else:
        assert db.audit[-1] == (A, U, "sim.ticket", "SIMULATED", db.now)
        with pytest.raises(KeyReused):
            progress(db, "extend", seconds=60, key="staff")
    assert progress(db, "staff").state == "done"
    assert db.audit[-1] == (A, U, "sim.ticket", "accepted", db.now)
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, 2)


@pytest.mark.parametrize(
    "fault",
    [
        "foreign",
        "bill",
        "sale",
        "order",
        "history",
        "recipe",
        "amount",
        "stock-plan",
        "stock-event",
    ],
)
def test_staff_requires_matching_store_order_revision_and_reserved_recipe(fault):
    db = setup_store()
    start(db)
    ticket = progress(db, "insert")
    sale = db.load(A, "sale", ORDER)
    if fault == "foreign":
        db.save(A, "ticket", ORDER, replace(ticket, store=B))
    elif fault == "bill":
        db.save(A, "sale", ORDER, replace(sale, bill=replace(sale.bill, store=B)))
    elif fault == "sale":
        db.save(A, "sale", ORDER, replace(sale, order=replace(sale.order, version=2)))
    elif fault == "order":
        db.save(A, "ticket", ORDER, replace(ticket, revision=2))
    elif fault == "history":
        db.save(A, "requirements-history", (ORDER, 1), None)
    elif fault == "recipe":
        db.save(
            A,
            "requirements-recipes",
            (ORDER, 1),
            (Recipe(A, "L", 1, (Ingredient("도우", "개", 2),)),),
        )
    elif fault == "amount":
        db.save(A, "balance", ("도우", "개"), stock.Balance(5, 1, 0))
    elif fault == "stock-plan":
        db.save(A, "stock-plan", ORDER, (sale.selection, (Ingredient("도우", "개", 1),)))
    else:
        db.save(A, "stock-event", db.load(A, "stock-head", ORDER).command.event, None)
    before = db.rows.copy(), db.events.copy()
    with pytest.raises((BusinessRejected, PermissionError)):
        progress(db, "staff", revision=1)
    assert (db.rows, db.events) == before


@pytest.mark.parametrize(
    "stage,expected,balance",
    [
        ("waiting", "released", stock.Balance(5, 0, 0)),
        ("cooking", "waste_review", stock.Balance(5, 2, 0)),
        ("baking", "waste_review", stock.Balance(5, 2, 0)),
        ("done", "waste_review", stock.Balance(5, 0, 2)),
    ],
)
def test_confirmed_cancel_changes_only_ticket_and_stock_without_auto_return(
    stage, expected, balance
):
    db = setup_store()
    session = db.session(A, U)
    sale = db.load(A, "sale", ORDER)
    if stage != "waiting":
        start(db)
    if stage == "baking":
        progress(db, "insert")
    if stage == "done":
        finish_pizza(db)
    ticket = db.load(A, "ticket", ORDER)
    sequence = db.load(A, "stock-head", ORDER).command.sequence + 1
    event = stock.Event(A, ORDER, UUID(int=500), sequence, "cancel")
    with pytest.raises(BusinessRejected, match="UNCONFIRMED"):
        cancel_reservation(session, event, "cancel")
    assert db.load(A, "ticket", ORDER) == ticket
    db.settings["committed"][A, event.event] = event
    movement = cancel_reservation(session, event, "cancel")
    assert movement.state == expected
    assert cancel_reservation(session, event, "replay") == movement
    assert db.load(A, "sale", ORDER) == sale
    cancelled = db.load(A, "ticket", ORDER)
    assert cancelled.state == "cancelled" and cancelled.actual == ticket.actual
    assert cancelled.version == ticket.version + 1
    with pytest.raises(BusinessRejected):
        progress(db, "staff", key="late")
    assert db.load(A, "balance", ("도우", "개")) == balance


def test_linked_board_and_raw_events_cannot_skip_the_transaction():
    db = setup_store()
    session = db.session(A, U)
    repository = SimpleNamespace(
        transaction=lambda: nullcontext(repository),
        allowed=lambda *_: True,
        load=lambda store, order: db.load(store, "ticket", order),
        prior=db.prior,
        now=0,
        outcome="ok",
    )
    board = Board(A, U, repository)
    with pytest.raises(PermissionError):
        board.run(Action(A, ORDER, 1, "start"), key="start")
    start(db)
    baking = progress(db, "insert")
    before = db.rows.copy()
    with pytest.raises(PermissionError):
        board.run(Action(A, ORDER, baking.version, "staff"), key="staff")
    for name in ("cancel", "staff"):
        event = mark(db, A, name, 3, 1)
        with pytest.raises(PermissionError):
            stock.apply(db, event)
        with pytest.raises(PermissionError):
            consume_event(session, event, "raw")
    with pytest.raises(BusinessRejected, match="INVALID_ACTION"):
        progress(db, "cancel")
    assert db.rows == before


def test_out_of_order_cancel_never_releases_a_started_reservation_even_if_head_rewound():
    db = setup_store()
    session = db.session(A, U)
    acceptance = db.load(A, "stock-head", ORDER)
    start(db)
    early = mark(db, A, "cancel", 4, 1)
    with pytest.raises(BusinessRejected, match="SEQUENCE"):
        cancel_reservation(session, early, "ahead")
    db.save(A, "stock-head", ORDER, acceptance)
    delayed = stock.Event(A, ORDER, UUID(int=501), 2, "cancel")
    db.settings["committed"][A, delayed.event] = delayed
    before = db.rows.copy()
    with pytest.raises(BusinessRejected, match="KITCHEN"):
        cancel_reservation(session, delayed, "rewound")
    assert db.rows == before and reserved(db) == 2


def test_invalid_measurement_and_wrong_store_cannot_complete_the_linked_ticket():
    db = setup_store()
    start(db)
    baking = progress(db, "insert")
    session = db.session(A, U)
    with pytest.raises(PermissionError):
        progress_kitchen(session, Action(B, ORDER, baking.version, "staff", revision=1), "cross")
    db.save(A, "ticket", ORDER, replace(baking, actual=50))
    before = db.rows.copy()
    with pytest.raises(BusinessRejected, match="KITCHEN"):
        progress(db, "staff")
    assert db.rows == before


def approve_pin(db, command, *, actor=U, decision=True):
    """A verifier is injected by the store, never by the command."""
    ticket = db.load(command.store, "ticket", command.order)
    before = db.load(command.store, "sale", command.order).order

    def verified(target):
        return (
            target.actor == actor
            and target.command == command
            and target.before == before
            and target.ticket == ticket
            and decision
        )

    db.settings["owner_pin_verified"] = verified


def test_waiting_full_cancel_commits_with_pin_and_releases_once():
    from restaurant.workflows.order_changes import read_collection

    db = setup_store()
    full = replace(CANCEL, counts=(2,))
    approve_pin(db, full)
    first = apply(db, full)
    assert first == apply(db, full)
    assert reserved(db) == 0 and reserved(db, B) == 2
    assert db.load(A, "stock-head", ORDER).state == "released"
    assert db.load(A, "ticket", ORDER).state == "cancelled"
    sale = db.load(A, "sale", ORDER)
    assert (sale.order.order, sale.order.number, sale.order.version) == (ORDER, 42, 2)
    assert sale.order.cancelled and sale.bill.total == Money.won(0)
    assert read_collection(ctx(A), db.session(A, U), ORDER).outstanding == 0
    with pytest.raises(BusinessRejected):
        apply(db, replace(COLLECT, version=2, displayed_total=Money.won(0)))
    with pytest.raises(BusinessRejected):
        apply(db, replace(HALVE, version=2))


@pytest.mark.parametrize("stage", ["cooking", "timer", "done"])
@pytest.mark.parametrize("waste", [True, False])
def test_linked_cancel_reconciles_actual_waste_and_keeps_consumption(stage, waste):
    from restaurant.orders.public import cancellation_counts

    db = setup_store()
    start(db)
    if stage == "done":
        finish_pizza(db)
    elif stage == "timer":
        progress(db, "insert")
        db.now += timedelta(seconds=360)
        assert progress(db, "timer").actual is None
    full = replace(CANCEL, counts=(2,), waste=waste)
    clean = replace(full, reason=None) if stage == "done" else full
    approve_pin(db, clean)
    if stage == "done":
        full = replace(full, reason="must-never-persist")
    event = apply(db, full)
    assert event.request == clean and event.after.remaining == (0,)
    assert event.completed_at == (60 if stage == "done" else None)
    assert event.delta == -14000
    assert db.load(A, "ticket", ORDER).state == "cancelled"
    assert db.load(A, "stock-head", ORDER).waste is waste
    assert db.load(A, "balance", ("도우", "개")) == (
        stock.Balance(5, 0, 2) if stage == "done" else stock.Balance(5, 2, 0)
    )
    assert reserved(db, B) == 2
    del db.settings["owner_pin_verified"]
    assert apply(db, clean) == event
    assert cancellation_counts(ctx(A), [event, event]) == {DAY: 1}
    with pytest.raises(KeyReused):
        apply(db, replace(clean, waste=not waste))
    assert "must-never-persist" not in repr((db.keys, db.rows, db.audit, db.events))
    assert db.audit.count((A, U, "sim.cancel", "accepted", db.now)) == 1


def test_timer_does_not_waive_reason_and_invalid_waste_cannot_prove_a_decision():
    db = setup_store()
    start(db)
    progress(db, "insert")
    db.now += timedelta(seconds=360)
    progress(db, "timer")
    before = db.rows.copy()
    for index, (waste, reason) in enumerate([(False, None), (None, "mistake"), (1, "mistake")]):
        invalid = replace(CANCEL, counts=(2,), waste=waste, reason=reason)
        approve_pin(db, invalid)
        with pytest.raises(BusinessRejected, match="REASON|WASTE|INVALID_CANCEL"):
            apply(db, invalid, key=f"invalid-{index}")
    assert db.rows == before


@pytest.mark.parametrize("preview", [True, False], ids=["preview", "save"])
@pytest.mark.parametrize(
    "edit",
    [
        Edit(A, ORDER, 1, (2,), (Addition(PIZZA, 1),), 23000),
        Edit(A, ORDER, 1, (0,), (Addition(PASTA, 1),), 8000),
        Edit(A, ORDER, 1, (3,), (), 21000),
    ],
    ids=["add", "replace-cheaper", "increase-kept"],
)
def test_done_rejects_new_items_and_increases_even_with_owner_pin(edit, preview):
    db = setup_store()
    if edit.add:
        approve(db, edit)
    start(db)
    finish_pizza(db)
    approve_pin(db, edit)
    before = db.rows.copy(), db.events.copy()
    with pytest.raises(BusinessRejected, match="KITCHEN"):
        if preview:
            preview_change(ctx(A), db.session(A, U), edit)
        else:
            apply(db, edit)
    assert (db.rows, db.events) == before


def test_done_edit_reprices_without_recooking_and_cancel_keeps_the_original_consumption():
    db = setup_store()
    start(db)
    finish_pizza(db)
    approve(db, HALVE)
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        apply(db, HALVE)
    approve_pin(db, HALVE)
    edited = apply(db, replace(HALVE, reason="must-never-persist"))
    assert edited == apply(db, HALVE)
    assert (edited.order, edited.number, edited.version, edited.snapshot.total.amount) == (
        ORDER,
        42,
        2,
        7000,
    )
    assert db.load(A, "ticket", ORDER).state == "done"
    assert db.load(A, "stock-head", ORDER).command.kind == "staff"
    cancel = Cancel(A, ORDER, 2, (1,), waste=False)
    approve_pin(db, cancel)
    assert apply(db, cancel).delta == -7000
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, 2)
    assert "must-never-persist" not in repr((db.keys, db.rows, db.audit, db.events))


@pytest.mark.parametrize(
    "fault", ["pending", "fake", "foreign", "actor", "truthy", "paid", "prepaid"]
)
def test_unverified_completion_approval_or_collection_never_cancels(fault):
    db = setup_store()
    start(db)
    if fault == "fake":
        row = progress(db, "insert")
        db.save(A, "ticket", ORDER, replace(row, state="done", actual=0))
    else:
        finish_pizza(db)
    if fault == "paid":
        apply(db, COLLECT)
    elif fault == "prepaid":
        sale = db.load(A, "sale", ORDER)
        db.save(A, "sale", ORDER, replace(sale, bill=replace(sale.bill, prepaid=True)))
    full = Cancel(A, ORDER, 1, (2,), waste=False)
    if fault != "pending":
        approve_pin(
            db,
            replace(full, store=B) if fault == "foreign" else full,
            actor=B if fault == "actor" else U,
            decision=1 if fault == "truthy" else True,
        )
    before = db.rows.copy()
    with pytest.raises(
        BusinessRejected, match="PAID" if fault in ("paid", "prepaid") else "KITCHEN|APPROVAL"
    ):
        apply(db, full)
    assert db.rows == before


def test_failed_completed_cancel_rolls_back_and_retries_without_saving_reason(monkeypatch):
    db = setup_store()
    start(db)
    finish_pizza(db)
    full = Cancel(A, ORDER, 1, (2,), waste=True)
    approve_pin(db, full)
    before = db.rows.copy(), db.events.copy()
    save = db.save

    def fail(store, kind, ref, value):
        save(store, kind, ref, value)
        if kind == "sale":
            raise BusinessRejected("SIMULATED")

    monkeypatch.setattr(db, "save", fail)
    with pytest.raises(BusinessRejected, match="SIMULATED"):
        apply(db, replace(full, reason="must-never-persist"))
    assert (db.rows, db.events) == before
    assert "must-never-persist" not in repr((db.keys, db.audit))
    with pytest.raises(KeyReused):
        apply(db, replace(full, waste=False))
    monkeypatch.setattr(db, "save", save)
    assert apply(db, full) == apply(db, full)


@pytest.mark.parametrize("rival", ["start", "staff", "collect", "duplicate"])
def test_whole_order_cancel_races_only_the_approved_ticket_and_bill(rival):
    db = setup_store()
    full = replace(CANCEL, counts=(2,))
    if rival == "staff":
        start(db)
        progress(db, "insert")
        full = replace(full, waste=True)
    elif rival in ("collect", "duplicate"):
        start(db)
        finish_pizza(db)
        full = replace(full, reason=None, waste=False)
    approve_pin(db, full)
    barrier = Barrier(2, timeout=5)

    def run(name):
        barrier.wait()
        try:
            if name == "start":
                return start(db)
            if name == "staff":
                return progress(db, "staff", revision=1, version=3)
            if name == "collect":
                return apply(db, COLLECT)
            return apply(db, full)
        except BusinessRejected as exc:
            assert exc.code in {"APPROVAL", "PAID", "REVISION", "CANCELLED", "KITCHEN"}
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(run, ("cancel", rival)))
    if rival == "duplicate":
        assert results[0] == results[1] and results[0] is not None
    else:
        assert results.count(None) == 1
    sale = db.load(A, "sale", ORDER)
    assert sale.order.cancelled == (results[0] is not None)
    assert (db.load(A, "ticket", ORDER).state == "cancelled") == sale.order.cancelled
    assert (db.load(A, "stock-head", ORDER).command.kind == "cancel") == sale.order.cancelled
    assert db.audit.count((A, U, "sim.cancel", "accepted", db.now)) == int(sale.order.cancelled)
    assert reserved(db, B) == 2


def test_completed_cancel_replay_requires_session_and_matching_staff_audit():
    db = setup_store()
    start(db)
    finish_pizza(db)
    full = Cancel(A, ORDER, 1, (2,), waste=False)
    approve_pin(db, full)
    event = apply(db, full)
    db.grants.remove((A, U))
    with pytest.raises(PermissionError):
        apply(db, full)
    db.grants.add((A, U))
    db.keys[A, U, "sim.cancel", "same"] = (full, replace(event, completed_at=61))
    with pytest.raises(BusinessRejected, match="INVALID_RECEIPT"):
        apply(db, full)


def test_explicit_pin_denial_cannot_fall_back_to_legacy_approval_or_rebind_key():
    db = setup_store()
    db.settings["owner_pin_verified"] = lambda target: False
    before = db.rows.copy()
    for command in (CANCEL, HALVE):
        with pytest.raises(BusinessRejected, match="APPROVAL"):
            apply(db, command)
    assert db.rows == before
    approve_pin(db, replace(CANCEL, counts=(2,)))
    with pytest.raises(KeyReused):
        apply(db, replace(CANCEL, counts=(2,)))
    approve_pin(db, CANCEL)
    assert apply(db, CANCEL).delta == -7000


def test_rejected_cancel_rechecks_pin_after_completion_without_rebinding_or_saving_reason():
    db = setup_store()
    full = replace(CANCEL, counts=(2,), waste=False)
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        apply(db, full)
    start(db)
    finish_pizza(db)
    clean = replace(full, reason=None)
    before = db.rows.copy()
    with pytest.raises(KeyReused):
        apply(db, replace(full, reason="different"))
    with pytest.raises(KeyReused):
        apply(db, replace(full, waste=True))
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        apply(db, full)
    assert db.rows == before
    assert "mistake" not in repr((db.keys, db.audit, db.rows, db.events))
    approve_pin(db, clean)
    event = apply(db, full)
    assert event.request == clean and event == apply(db, clean)
    assert "mistake" not in repr((db.keys, db.audit, db.rows, db.events))


@pytest.mark.parametrize("preview", [True, False], ids=["preview", "save"])
def test_waiting_edit_rejects_free_text_before_binding_a_key_or_audit(preview):
    db = setup_store()
    edit = replace(HALVE, reason="must-never-persist")
    db.settings["edit_approvals"][A, U, edit] = db.settings["edit_approvals"][A, U, HALVE]
    approve_pin(db, edit)
    with pytest.raises(BusinessRejected, match="REASON"):
        if preview:
            preview_change(ctx(A), db.session(A, U), edit)
        else:
            apply(db, edit)
    assert "must-never-persist" not in repr((db.keys, db.rows, db.audit, db.events))


def test_stale_change_after_staff_does_not_persist_a_reason_or_affect_original_replay():
    db = setup_store()
    first = apply(db, HALVE)
    # A legacy successful edit had a reason in both the receipt and the approval.
    old = replace(HALVE, reason="before")
    db.keys[A, U, "sim.order.edit", "same"] = (old, first)
    audit = db.load(A, "order-change", (ORDER, 1))
    legacy = replace(audit, target=replace(audit.target, command=old))
    db.save(A, "order-change", (ORDER, 1), legacy)
    start(db, revision=2)
    finish_pizza(db)
    with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
        apply(db, replace(old, reason="must-never-persist"), key="late")
    assert "must-never-persist" not in repr((db.rows, db.audit, db.keys))
    assert first == apply(db, old)
    with pytest.raises(KeyReused):
        apply(db, HALVE)


def test_staff_at_zero_can_cancel_without_reason_but_not_without_policy_or_waste():
    db = setup_store()
    swap = Edit(A, ORDER, 1, (0,), (Addition(PASTA, 1),), 8000)
    approve(db, swap)
    apply(db, swap)
    start(db, revision=2)
    assert progress(db, "staff").actual == 0
    cancel = Cancel(A, ORDER, 2, (1,), waste=True)
    approve_pin(db, cancel)
    with pytest.raises(BusinessRejected, match="HOLD"):
        change(ctx(A), db.session(A, U), cancel, key="no-policy", today=DAY)
    missing = replace(cancel, waste=None)
    approve_pin(db, missing)
    with pytest.raises(BusinessRejected, match="WASTE"):
        apply(db, missing, key="no-waste")
    approve_pin(db, cancel)
    assert apply(db, cancel).completed_at == 0
    assert db.load(A, "balance", ("면", "개")) == stock.Balance(5, 0, 1)


def test_done_edit_allows_pending_notice_recovery_on_the_manufactured_revision():
    db = setup_store()
    db.settings["outcome"] = "failed"
    start(db)
    finish_pizza(db)
    approve(db, HALVE)
    approve_pin(db, HALVE)
    assert apply(db, HALVE).version == 2
    db.now += timedelta(seconds=2)
    db.settings["outcome"] = "ok"
    head = db.load(A, "stock-head", ORDER)
    assert progress(db, "retry", revision=1).notice == "sent"
    assert db.load(A, "stock-head", ORDER) == head
    cancel = Cancel(A, ORDER, 2, (1,), waste=True)
    approve_pin(db, cancel)
    assert apply(db, cancel).completed_at == 60
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, 2)


def test_completed_cancellation_requires_owner_even_with_positive_verifier():
    db = setup_store()
    start(db)
    finish_pizza(db)
    full = replace(CANCEL, counts=(2,), reason=None, waste=False)
    db.settings["owner_pin_verified"] = lambda target: True
    staff = ctx(A)
    staff.role = Role.STAFF
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        change(
            staff,
            db.session(A, U),
            full,
            key="staff-cancel",
            policy=CancelPolicy(frozenset({"mistake"}), "order_day"),
            today=DAY,
        )
    assert not db.load(A, "sale", ORDER).order.cancelled


def test_completed_cancellation_rejects_same_order_id_from_another_store():
    db = setup_store()
    start(db)
    finish_pizza(db)
    full = replace(CANCEL, counts=(2,), reason=None, waste=True)
    approve_pin(db, full)
    with pytest.raises(PermissionError):
        apply(db, full, store=B)
    assert not db.load(A, "sale", ORDER).order.cancelled
    assert reserved(db, B) == 2


def test_completed_edit_requires_owner_before_price_confirmation():
    db = setup_store()
    start(db)
    finish_pizza(db)
    approve(db, HALVE)
    approve_pin(db, HALVE)
    staff = ctx(A)
    staff.role = Role.STAFF
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        change(staff, db.session(A, U), HALVE, key="staff-edit")
    assert db.load(A, "sale", ORDER).order.version == 1


@pytest.mark.parametrize("counts", [(1,), (2,)])
def test_waiting_cancellation_rejects_premature_waste(counts):
    db = setup_store()
    premature = replace(CANCEL, counts=counts, waste=True)
    approve_pin(db, premature)
    with pytest.raises(BusinessRejected, match="WASTE"):
        apply(db, premature)
    assert db.load(A, "ticket", ORDER).state == "waiting"
    assert reserved(db) == 2


@pytest.mark.parametrize("stage", ["cooking", "baking"])
def test_kitchen_revision_requires_separate_acceptance_and_replaces_the_old_timer(stage):
    db = setup_store()
    start_cooking(db.session(A, U), mark(db, A, "start", 2, 1), "start")
    if stage == "baking":
        progress(db, "insert")
    ticket = db.load(A, "ticket", ORDER)
    approve_pin(db, HALVE)
    db.settings["kitchen_edit_verified"] = lambda target: 1
    approve(db, HALVE)
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        apply(db, HALVE)
    assert db.load(A, "ticket", ORDER) == ticket and reserved(db) == 2
    db.settings["kitchen_edit_verified"] = lambda target: (
        target.ticket == ticket and target.preview.after.total.amount == 7000
    )
    assert apply(db, HALVE) == apply(db, HALVE)
    updated = db.load(A, "ticket", ORDER)
    assert updated.revision == 2 and updated.version == ticket.version + 1
    assert updated.state == "cooking" and updated.due is None and reserved(db) == 1
    with pytest.raises(BusinessRejected, match="REVISION"):
        progress(db, "staff", revision=1, key="late")
    progress(db, "insert", key="reinsert")
    progress(db, "staff", key="ready")
    assert db.load(A, "balance", ("도우", "개")) == stock.Balance(5, 0, 1)


def test_no_kitchen_edit_after_preparation_notice():
    db = setup_store()
    start_cooking(db.session(A, U), mark(db, A, "start", 2, 1), "start")
    progress(db, "insert")
    db.now += timedelta(seconds=360)
    progress(db, "timer")
    db.settings["kitchen_edit_verified"] = lambda target: True
    approve_pin(db, HALVE)
    with pytest.raises(BusinessRejected, match="KITCHEN"):
        approve(db, HALVE)


def test_paid_equal_swap_keeps_audit_and_requires_current_bill_and_owner():
    from restaurant.workflows.order_changes import read_collection

    db = setup_store()
    receipt = replace(COLLECT, amount=Money.won(14000))
    paid = apply(db, receipt)
    swap = Edit(A, ORDER, 1, (1,), (Addition(PASTA, 1),), 14000)
    db.settings["catalog"][A][PASTA] = menu("pasta", 7000)
    approve_pin(db, swap)
    db.settings["paid_exchange_verified"] = lambda target, bill: False
    approve(db, swap)
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        apply(db, swap)
    db.settings["paid_exchange_verified"] = lambda target, bill: bill == paid
    result = apply(db, swap)
    assert apply(db, swap) == result
    sale = db.load(A, "sale", ORDER)
    assert sale.order.snapshot.items[-1].menu_item_id == PASTA
    assert sale.bill == replace(paid, version=3)
    assert read_collection(ctx(A), db.session(A, U), ORDER).status == "confirmed"
    correction = replace(receipt, version=2, correct=True, method="external_card")
    with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
        apply(db, correction, key="stale")
    updated = apply(db, replace(correction, version=3), key="correct")
    assert updated.version == 4 and updated.history[0] == paid.history[0]
    audit = db.load(A, "order-change", (ORDER, 1))
    foreign = replace(audit.target, command=replace(swap, store=B))
    db.save(A, "order-change", (ORDER, 1), replace(audit, target=foreign))
    with pytest.raises(BusinessRejected, match="INVALID_LEDGER"):
        read_collection(ctx(A), db.session(A, U), ORDER)
    db.save(A, "order-change", (ORDER, 1), None)
    with pytest.raises(BusinessRejected, match="INVALID_LEDGER"):
        read_collection(ctx(A), db.session(A, U), ORDER)


@pytest.mark.parametrize("amount,price", [(7000, 7000), (14000, 9000)])
def test_exchange_cannot_bypass_partial_collection_or_repricing(amount, price):
    db = setup_store()
    apply(db, replace(COLLECT, amount=Money.won(amount)))
    swap = Edit(A, ORDER, 1, (1,), (Addition(PASTA, 1),), 14000)
    db.settings["catalog"][A][PASTA] = menu("pasta", price)
    db.settings["paid_exchange_verified"] = lambda target, bill: True
    approve_pin(db, swap)
    with pytest.raises(BusinessRejected, match="PAID"):
        approve(db, swap)


def test_collection_origin_keeps_only_scoped_opaque_references_and_never_rebinds():
    db = setup_store()
    device, session, external = UUID(int=21), UUID(int=22), UUID(int=23)
    db.settings["collection_origin"] = lambda cmd: (device, session, external)
    cmd = replace(COLLECT, method="external_card")
    result = apply(db, cmd)
    expected = (A, ORDER, 1, device, session, external)
    assert db.load(A, "collection-origin", (ORDER, 1)) == expected
    db.settings["collection_origin"] = lambda cmd: (device, session, "private")
    assert apply(db, cmd) == result
    assert db.load(A, "collection-origin", (ORDER, 1)) == expected
    with pytest.raises(BusinessRejected, match="ORIGIN"):
        apply(db, replace(cmd, version=2, correct=True), key="bad")
    assert db.load(A, "sale", ORDER).bill == result


@pytest.mark.parametrize("method,review", [("cash", "cash_return"), ("external_card", "card_void")])
def test_refund_check_is_owner_only_and_never_changes_the_ledger(method, review):
    from restaurant.workflows.order_changes import review_cancellation

    db = setup_store()
    apply(db, replace(COLLECT, method=method, amount=Money.won(10000)))
    before = db.rows.copy()
    impact = review_cancellation(ctx(A), db.session(A, U), CANCEL)
    assert (impact.sales_loss, impact.remaining_total, impact.refund_due) == (7000, 7000, 3000)
    assert impact.review == review and impact.waste_loss is None
    assert db.rows == before
    with pytest.raises(PermissionError):
        review_cancellation(ctx(B), db.session(B, U), CANCEL)
    staff = ctx(A)
    staff.role = Role.STAFF
    with pytest.raises(PermissionError):
        review_cancellation(staff, db.session(A, U), CANCEL)
    with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
        review_cancellation(ctx(A), db.session(A, U), replace(CANCEL, version=2))


def test_prepaid_and_unknown_recipe_cost_are_never_direct_income_or_zero_cost():
    from restaurant.workflows.order_changes import review_cancellation

    db = setup_store()
    start_cooking(db.session(A, U), mark(db, A, "start", 2, 1), "start")
    sale = db.load(A, "sale", ORDER)
    db.save(A, "sale", ORDER, replace(sale, bill=replace(sale.bill, prepaid=True)))
    full = replace(CANCEL, counts=(2,), waste=True)
    review = review_cancellation(ctx(A), db.session(A, U), full)
    assert review.review == "app_status" and review.refund_due is None and review.waste_loss is None
    db.settings["cancellation_basis"] = lambda original: ((), (2400,))
    assert review_cancellation(ctx(A), db.session(A, U), full).waste_loss == 4800
    assert db.load(A, "stock-head", ORDER).state == "reserved"


def test_expired_oven_timer_cannot_be_cleared_by_late_edit():
    db = setup_store()
    start_cooking(db.session(A, U), mark(db, A, "start", 2, 1), "start")
    progress(db, "insert")
    db.settings["kitchen_edit_verified"] = lambda target: True
    approve_pin(db, HALVE)
    approve(db, HALVE)
    db.now += timedelta(seconds=360)
    with pytest.raises(BusinessRejected, match="KITCHEN"):
        apply(db, HALVE)


def test_review_uses_frozen_lines_after_an_earlier_line_disappears():
    from restaurant.workflows.order_changes import review_cancellation

    db = setup_store()
    add = Edit(A, ORDER, 1, (2,), (Addition(PASTA, 2),), 30000)
    approve(db, add)
    apply(db, add, key="add")
    first = replace(CANCEL, version=2, counts=(2, 0))
    db.settings["cancel_approvals"].add((A, U, first))
    apply(db, first, key="remove-first")
    seen = []

    def basis(original):
        seen.append(original.order.version)
        return ((), (111, 222))

    db.settings["cancellation_basis"] = basis
    second = replace(CANCEL, version=3, counts=(1,))
    assert review_cancellation(ctx(A), db.session(A, U), second).sales_loss == 8000
    assert seen == [2]
    db.settings["cancel_approvals"].add((A, U, second))
    apply(db, second, key="remove-next")
    assert (
        review_cancellation(ctx(A), db.session(A, U), replace(second, version=4)).remaining_total
        == 0
    )
    assert seen == [2, 2]
    db.save(A, "order-change", (ORDER, 2), None)
    with pytest.raises(BusinessRejected, match="DISCOUNT_REVIEW"):
        review_cancellation(ctx(A), db.session(A, U), replace(second, version=4))


def test_conditional_discount_needs_owner_review_without_a_refund_quote_or_writes():
    from restaurant.orders.domain.snapshots import Adjustment
    from restaurant.orders.public import ConditionalDiscount
    from restaurant.workflows.order_changes import review_cancellation

    db = setup_store()
    sale = db.load(A, "sale", ORDER)
    discount = Adjustment("discount", "최소 주문", Money.won(1000))
    snap = replace(sale.order.snapshot, adjustments=(discount,))
    updated = replace(
        sale, order=replace(sale.order, snapshot=snap), bill=replace(sale.bill, total=snap.total)
    )
    db.save(A, "sale", ORDER, updated)
    before = db.rows.copy()
    rule = ConditionalDiscount(None, minimum_subtotal=10000)
    db.settings["cancellation_basis"] = lambda original: ((rule,), None)
    with pytest.raises(BusinessRejected, match="DISCOUNT_REVIEW"):
        review_cancellation(ctx(A), db.session(A, U), CANCEL)
    with pytest.raises(PermissionError):
        review_cancellation(ctx(B), db.session(B, U), CANCEL)
    rule = replace(rule, minimum_subtotal=7000)
    preview = review_cancellation(ctx(A), db.session(A, U), CANCEL)
    assert preview.sales_loss == preview.remaining_total == 6500
    assert db.rows == before
