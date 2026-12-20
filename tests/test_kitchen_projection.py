"""Bind the test-only screen's small snapshot pair to the KDS-01 rehearsal history."""

import json
from pathlib import Path
from uuid import uuid4

from fixtures.kitchen_rehearsal import Board, Signal


def test_screen_samples_follow_the_last_recorded_signal_per_order():
    sample = json.loads(
        (Path(__file__).resolve().parents[1] / "fixtures/kitchen-recovery.json").read_text()
    )
    store = uuid4()
    orders = {uuid4(): 45, uuid4(): 46}
    first, second = orders
    x, y, z = uuid4(), uuid4(), uuid4()
    board = Board(store, {(None, x), (x, y), (y, z)})

    def current():
        latest = [ticket.history[-1] for ticket in board.snapshot()]
        latest.sort(key=lambda signal: orders[signal.order])
        assert all(signal.store == store for signal in latest)
        return {"store": "A", "tickets": [{"order": orders[s.order], "seq": s.seq} for s in latest]}

    assert board.accept(Signal(store, first, uuid4(), 1, x))
    assert sample["initial"] == current()
    assert board.accept(Signal(store, first, uuid4(), 2, y))
    assert board.accept(Signal(store, second, uuid4(), 1, x))
    assert board.accept(Signal(store, first, uuid4(), 3, z))
    assert sample["newer"] == current()
