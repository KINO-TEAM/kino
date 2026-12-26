from dataclasses import replace
from uuid import UUID

import pytest
from restaurant.operations.public import compare_closing

from fixtures.closing.field import STORE
from fixtures.closing.ledgers import ITEMS, ORDERS, normalize


def change(book, **changes):
    return replace(book, rows=(replace(book.rows[0], **changes), *book.rows[1:]))


def test_store_boundary_and_replay():
    request = normalize(ORDERS, ITEMS)
    b = UUID(int=2)
    assert compare_closing(request, b).root.scope == "unavailable"
    mixed = normalize(ORDERS, replace(ITEMS, store=b))
    assert compare_closing(mixed, STORE).root.scope == "unavailable"
    assert request == normalize(ORDERS, ITEMS)
    assert compare_closing(request, STORE) == compare_closing(normalize(ORDERS, ITEMS), STORE)


def test_reject_clone_missing_discount_and_duplicate_item():
    for book in (
        ORDERS,
        replace(ITEMS, origin=ORDERS.origin),
        change(ITEMS, discount=None),
        replace(ITEMS, rows=ITEMS.rows + ITEMS.rows[:1]),
        change(ITEMS, gross=True),
        change(ITEMS, cancelled=999999),
    ):
        with pytest.raises(ValueError):
            normalize(ORDERS, book)


def test_cutoff_discount_and_partial_cancel():
    req = normalize(ORDERS, ITEMS)
    assert [r.total for r in req.base.rows] == [8000, 5000]
    assert [r.total for r in req.other.rows] == [8100, 8100, 4900]
    result = compare_closing(req, STORE).root
    assert result.scope == "orders" and result.delta == 0
    assert sorted(d.delta for d in result.differences) == [-100, 100]


def test_no_verified_key_only_discloses_totals():
    items = replace(ITEMS, rows=tuple(replace(r, key=None) for r in ITEMS.rows))
    result = compare_closing(normalize(ORDERS, items), STORE).root
    assert result.scope == "totals" and result.other_total == 13000
    assert not hasattr(result, "differences")
