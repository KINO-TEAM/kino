"""ADR-016 rehearsal only. D03 and D13 do not yet specify when stock changes."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4

import pytest
from restaurant.shared.idempotency import InputHasher, Receipt
from sqlalchemy import text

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


@pytest.mark.integration
def test_core_order_has_no_inventory_event_or_test_consumer(synthetic_order, migrator_engine):
    service, item = synthetic_order
    ledger = Ledger(service.store_id, 1000, [])
    outcome = service.create(
        {"items": [{"menu_item_id": str(item), "quantity": 1}]},
        key=str(uuid4()),
        correlation_id=uuid4(),
        hasher=InputHasher(active=1, keys={1: b"w" * 32}),
    )
    assert isinstance(outcome, Receipt) and not outcome.replayed
    with migrator_engine.connect() as db:
        emitted = db.scalars(
            text("SELECT type FROM shared.outbox_events WHERE store_id=:store"),
            {"store": service.store_id},
        ).all()
    assert emitted == ["orders.order.placed"]
    assert ledger.history == () and ledger.balance == 1000
