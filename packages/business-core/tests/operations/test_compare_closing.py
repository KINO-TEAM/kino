"""Synthetic order exports only. Authentication is supplied independently."""

from uuid import UUID

import pytest
from kino_contracts.closing import ClosingRequest
from pydantic import ValidationError
from restaurant.operations.public import compare_closing

STORE = UUID(int=1)
A, B = "synthetic-S01", "synthetic-S02"


def row(local_id, key, total):
    return {"local_id": local_id, "common_key": key, "total": total}


def request(left, right, **other):
    header = dict(
        store_id=STORE,
        business_date="2026-12-21",
        cutoff="03:00",
        channel="baemin",
        currency="KRW",
        basis="order_total",
        discounts="after_store_discount",
        cancellations="partial_on_order_day",
        row_unit="order",
    )
    return ClosingRequest.model_validate(
        {
            "base": header | dict(source="synthetic-pos", rows=left),
            "other": header | dict(source="synthetic-channel", rows=right) | other,
        }
    )


def test_balanced_totals_still_report_both_differences():
    data = request([row(1, A, 24900), row(2, B, 25300)], [row(3, B, 24900), row(4, A, 25300)])
    original = data.model_dump()
    result = compare_closing(data, STORE)
    assert result.model_dump() == dict(
        scope="orders",
        base_total=50200,
        other_total=50200,
        delta=0,
        differences=[
            dict(common_key=A, base=24900, other=25300, delta=400),
            dict(common_key=B, base=25300, other=24900, delta=-400),
        ],
    )
    assert result == compare_closing(data, STORE)
    assert data.model_dump() == original


def test_repeated_item_total_without_key():
    data = request([row(1, A, 25000)], [row(1, None, 24900)] * 3, row_unit="item")
    assert compare_closing(data, STORE).model_dump() == dict(
        scope="totals", base_total=25000, other_total=24900, delta=-100
    )


def test_missing_zero_and_equal_rows():
    data = request([row(1, A, 0), row(2, B, 100)], [row(1, B, 100)])
    assert compare_closing(data, STORE).model_dump()["differences"] == [
        dict(common_key=A, base=0, other=None, delta=0)
    ]


@pytest.mark.parametrize(
    "second,unit",
    [
        (row(1, A, 1), "order"),
        (row(2, A, 1), "item"),
        (row(1, A, 2), "item"),
        (row(1, B, 1), "item"),
    ],
)
def test_unavailable(second, unit):
    data = request([row(1, A, 1)], [row(1, A, 1), second], row_unit=unit)
    assert compare_closing(data, STORE).model_dump().keys() == {"scope", "reason"}


def test_store_and_cutoff_are_independent_guards():
    rows = [row(1, A, 1)]
    for data, actor in [
        (request(rows, rows), UUID(int=2)),
        (request(rows, rows, store_id=UUID(int=2)), STORE),
        (request(rows, rows, cutoff="02:00"), STORE),
    ]:
        assert compare_closing(data, actor).model_dump() == dict(
            scope="unavailable", reason="scope"
        )
    assert compare_closing(request(rows, rows), STORE).root.differences == []


def test_empty_export_rejected():
    with pytest.raises(ValidationError):
        request([], [row(1, A, 1)])
