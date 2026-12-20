"""ADR-016 rehearsal only. D03 and D13 do not yet specify when stock changes."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier
from uuid import uuid4

import pytest
from restaurant.shared.idempotency import InputHasher, Receipt
from sqlalchemy import event, text
from sqlalchemy.sql import visitors

from fixtures.kitchen_rehearsal import Board, Signal
from fixtures.movement_rehearsal import Ledger, Movement
from fixtures.recipe_rehearsal import Amount, RecipeExample


def scenario():
    store, order = uuid4(), uuid4()
    x, y, z = uuid4(), uuid4(), uuid4()
    board = Board(store, {(None, x), (x, y), (y, z)})
    signals = [Signal(store, order, uuid4(), n, v) for n, v in enumerate((x, y, z), 1)]
    for signal in signals:
        assert board.accept(signal)
    recipe = RecipeExample({"sample": {"g": 1, "kg": 1000}}, {"A": {"sample": Amount(125, "g")}})
    needed = recipe.compare([("A", 2)], {"sample": Amount(1, "kg")}).required["sample"]
    a = Movement(signals[0], -needed)
    b = Movement(signals[1], needed, signals[0].event)
    c = Movement(signals[2], needed, signals[0].event)
    return board, Ledger(store, 1000, [a, b, c]), a, b, c


def test_only_fixture_movements_change_stock_and_reverse_exactly_once():
    board, ledger, a, b, c = scenario()
    assert not ledger.apply(board, b)
    assert ledger.apply(board, a)
    assert ledger.balance == 750
    for bad in (
        a,
        replace(a, delta=-251),
        replace(b, delta=1),
        replace(b, undo=uuid4()),
        replace(b, signal=replace(b.signal, store=uuid4())),
    ):
        assert not ledger.apply(board, bad)
    assert ledger.balance == 750
    assert ledger.apply(board, b)
    assert not ledger.apply(board, b)
    assert not ledger.apply(board, c)
    assert ledger.history == (a, b)
    assert ledger.balance == 1000


def test_unrecorded_signal_and_wrong_store_do_not_consume():
    board, ledger, a, _, _ = scenario()
    assert not ledger.apply(Board(a.signal.store, set()), a)
    assert not ledger.apply(board, replace(a, signal=replace(a.signal, event=uuid4())))
    other = Ledger(uuid4(), 1000, [])
    assert not other.apply(board, a)
    assert not ledger.history and not other.history


def test_approved_inputs_still_cannot_restore_arbitrary_quantities_or_another_order():
    board, _, a, b, _ = scenario()
    wrong = replace(b, delta=251)
    foreign = replace(b, signal=replace(a.signal, order=uuid4(), event=uuid4()))
    assert board.accept(foreign.signal)
    ledger = Ledger(a.signal.store, 1000, [a, wrong, foreign])
    assert ledger.apply(board, a)
    assert not ledger.apply(board, wrong)
    assert not ledger.apply(board, foreign)
    assert ledger.balance == 750 and ledger.history == (a,)


def test_duplicate_delivery_and_reversal_are_serialized():
    board, ledger, a, b, _ = scenario()

    def apply(movement):
        return ledger.apply(board, movement)

    with ThreadPoolExecutor(max_workers=4) as pool:
        for movement in (a, b):
            assert list(pool.map(apply, [movement] * 10)).count(True) == 1
    assert ledger.balance == 1000 and ledger.history == (a, b)


def test_two_replays_with_distinct_event_ids_cannot_reverse_the_same_sample_twice():
    # Two test snapshots disagree about the identifier of their second signal.
    first, _, a, b, _ = scenario()
    other = replace(b, signal=replace(b.signal, event=uuid4()))
    second = Board(a.signal.store, {(None, a.signal.value), (a.signal.value, b.signal.value)})
    assert second.accept(a.signal) and second.accept(other.signal)
    ledger = Ledger(a.signal.store, 1000, [a, b, other])
    assert ledger.apply(first, a)
    gate = Barrier(2)

    def attempt(pair):
        gate.wait(timeout=5)
        return ledger.apply(*pair)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(attempt, [(first, b), (second, other)])).count(True) == 1
    assert ledger.history in ((a, b), (a, other))
    assert ledger.balance == 1000


@pytest.mark.integration
def test_observed_core_writes_and_outbox_exclude_inventory(
    synthetic_order, migrator_engine, app_engine, monkeypatch
):
    # SQLAlchemy DML only. No assertion about unobserved SQL, triggers or external workers.
    service, item = synthetic_order
    writes = set()

    def capture(conn, clause, multiparams, params, execution_options):
        for node in visitors.iterate(clause):
            if getattr(node, "is_dml", False):
                writes.add(node.table.fullname)

    def forbidden(*args, **kwargs):
        pytest.fail("the real acceptance path called the test inventory ledger")

    monkeypatch.setattr(Ledger, "apply", forbidden)
    event.listen(app_engine, "before_execute", capture)
    try:
        outcome = service.create(
            {"items": [{"menu_item_id": str(item), "quantity": 1}]},
            key=str(uuid4()),
            correlation_id=uuid4(),
            hasher=InputHasher(active=1, keys={1: b"w" * 32}),
        )
    finally:
        event.remove(app_engine, "before_execute", capture)
    assert isinstance(outcome, Receipt) and not outcome.replayed
    with migrator_engine.connect() as db:
        emitted = db.scalars(
            text(
                "SELECT type FROM shared.outbox_events "
                "WHERE store_id=:store AND aggregate_id=:order"
            ),
            {"store": service.store_id, "order": outcome.body["id"]},
        ).all()
    assert emitted == ["orders.order.placed"]
    assert {"orders.orders", "orders.order_items"} <= writes
    assert writes <= {
        "orders.orders",
        "orders.order_items",
        "shared.outbox_events",
        "shared.audit_entries",
        "shared.write_guards",
        "shared.idempotency_records",
    }
