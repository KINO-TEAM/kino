"""KDS-01. Opaque input symbols for ADR-016. No D02 kitchen states or worker registration."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from restaurant.shared.idempotency import InputHasher, Receipt
from sqlalchemy import text

from fixtures.kitchen_rehearsal import Board, Signal


def test_order_identity_and_history_are_scoped_to_the_store():
    a, b, order = uuid4(), uuid4(), uuid4()
    x, y = uuid4(), uuid4()
    board = Board(a, {(None, x), (x, y)})
    one = Signal(a, order, uuid4(), 1, x)
    two = Signal(a, order, uuid4(), 2, y)
    assert not board.accept(replace(one, store=b))
    assert not board.accept(two)
    assert board.snapshot() == ()
    assert board.accept(one)
    original = board.snapshot()
    for invalid in (
        one,
        replace(one, event=uuid4()),
        replace(two, seq=3),
        replace(two, value=uuid4()),
        replace(two, event=one.event),
        replace(two, store=b),
        replace(two, order=uuid4()),
    ):
        assert not board.accept(invalid)
        assert board.snapshot() == original
    assert board.accept(two)
    assert not board.accept(replace(one, event=uuid4()))
    [ticket] = board.snapshot()
    assert ticket.id == original[0].id and ticket.history == (one, two)
    assert original[0].history == (one,)
    assert board.accept(replace(one, order=uuid4(), event=uuid4()))
    assert len(board.snapshot()) == 2
    other = Board(b, {(None, x)})
    assert other.accept(replace(one, store=b))
    assert other.snapshot()[0].id != ticket.id


def test_only_injected_relations_and_contiguous_sequence_numbers_are_accepted():
    store, order, x, y = uuid4(), uuid4(), uuid4(), uuid4()
    start = Signal(store, order, uuid4(), 1, x)
    assert not Board(store, set()).accept(start)
    board = Board(store, {(None, x), (x, y)})
    for seq in (True, 0, -1, 1.0, 2):
        assert not board.accept(replace(start, seq=seq))
    assert board.accept(start)
    skipped = replace(start, seq=3, event=uuid4())
    assert not board.accept(skipped)
    assert board.accept(replace(start, seq=2, event=uuid4(), value=y))
    assert not board.accept(skipped)


def test_concurrent_delivery_creates_a_single_ticket():
    store, order, x = uuid4(), uuid4(), uuid4()
    board = Board(store, {(None, x)})
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(
            pool.map(board.accept, [Signal(store, order, uuid4(), 1, x) for _ in range(8)])
        )
    assert outcomes.count(True) == 1
    [ticket] = board.snapshot()
    assert len(ticket.history) == 1


@pytest.mark.integration
def test_real_order_only_emits_order_event_until_explicit_fixture_delivery(
    synthetic_order, migrator_engine
):
    service, item = synthetic_order
    symbol = uuid4()
    board = Board(service.store_id, {(None, symbol)})
    command = {"items": [{"menu_item_id": str(item), "quantity": 1}]}

    def submit():
        return service.create(
            command,
            key="ticket-probe",
            correlation_id=uuid4(),
            hasher=InputHasher(active=1, keys={1: b"w" * 32}),
        )

    receipt = submit()
    assert isinstance(receipt, Receipt) and not receipt.replayed
    assert submit().replayed
    order = UUID(receipt.body["id"])
    with migrator_engine.connect() as db:
        event, kind, source = db.execute(
            text(
                "SELECT event_id,type,aggregate_id FROM shared.outbox_events WHERE store_id=:store"
            ),
            {"store": service.store_id},
        ).one()
    assert (kind, source) == ("orders.order.placed", order)
    assert not board.snapshot()
    sample = Signal(service.store_id, order, event, 1, symbol)
    assert board.accept(sample)
    assert not board.accept(sample)
    assert board.snapshot()[0].history == (sample,)
