from copy import deepcopy
from dataclasses import replace
from uuid import UUID

import pytest

from fixtures.closing.field import STORE
from fixtures.closing.ledgers import ITEMS, ORDERS
from fixtures.closing.parallel import replay


def test_store_and_session_gate():
    with pytest.raises(PermissionError, match="store"):
        replay(UUID(int=2), confirmed=True)
    with pytest.raises(PermissionError, match="confirmation"):
        replay(STORE, confirmed=False)


def test_read_only_repeat():
    before = deepcopy((ORDERS, ITEMS))
    run = replay(STORE, confirmed=True)
    assert run == replay(STORE, confirmed=True)
    assert before == (ORDERS, ITEMS)
    assert run.manual.inputs == 2 and run.preview.inputs == 0
    assert run.manual.delta == run.preview.delta == 0
    assert run.manual.order_differences is None and run.preview.order_differences == 2
    assert run.excluded == (("order_outside_day", 1), ("item_outside_day", 1))
    for step in (run.manual, run.preview):
        assert step.elapsed_seconds is None
        assert step.returns == 1


def test_expiry_returns_to_ledger_without_disclosure():
    run = replay(STORE, confirmed=True, expired=True)
    assert run.preview.delta is None and run.preview.order_differences is None
    assert run.preview.returns == 1 and run.preview.reason == "expired"


@pytest.mark.parametrize(
    "book,reason",
    [
        (replace(ITEMS, origin=ORDERS.origin), "expected independent"),
        (replace(ITEMS, rows=ITEMS.rows + ITEMS.rows[:1]), "ambiguous item"),
        (replace(ITEMS, rows=(replace(ITEMS.rows[0], discount=None),)), "invalid item"),
    ],
)
def test_invalid_source_stops_replay(book, reason):
    with pytest.raises(ValueError, match=reason):
        replay(STORE, confirmed=True, items=book)
