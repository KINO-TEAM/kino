from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, Role
from restaurant.orders.cancellation import Cancellation
from restaurant.orders.public import Cancel, CancelState, calculate, cancellation_totals
from restaurant.shared.idempotency import BusinessRejected
from restaurant.shared.money import Money

A, B, ORDER, ITEM, USER = (UUID(int=n) for n in range(1, 6))
DAY = date(2026, 12, 18)
NEXT = date(2026, 12, 19)


def ctx(store):
    return SimpleNamespace(store_id=store, user=AuthenticatedUser(USER), role=Role.OWNER)


def event(store):
    snapshot = calculate(
        ctx(store),
        [dict(menu_item_id=str(ITEM), quantity=2)],
        {ITEM: dict(name="pizza", price=Money.won(7000), sale_status="on_sale", groups=[])},
    )
    request = Cancel(store, ORDER, 1, (1,), "mistake")
    after = CancelState(ORDER, 2, DAY, snapshot, (1,))
    return Cancellation(USER, request, after, DAY, -7000)


def test_redelivery_once_per_store_order_and_revision_across_midnight():
    first = event(A)
    assert cancellation_totals(ctx(A), [first, replace(first)]) == {DAY: -7000}
    last = replace(
        first,
        request=replace(first.request, version=2),
        after=replace(first.after, version=3, remaining=(0,)),
        day=NEXT,
    )
    rows = [last, first, event(B), first, last]
    assert cancellation_totals(ctx(A), iter(rows)) == {DAY: -7000, NEXT: -7000}
    assert cancellation_totals(ctx(B), rows) == {DAY: -7000}


def test_conflicting_delivery_never_silently_changes_net_or_other_store():
    first = event(A)
    for conflict in (
        replace(first, delta=-8000),
        replace(first, day=NEXT),
        replace(first, actor=UUID(int=99)),
        replace(first, request=replace(first.request, reason="other")),
        replace(first, request=replace(first.request, counts=(True,))),
        replace(first, after=replace(first.after, version=3)),
        replace(first, after=replace(first.after, remaining=(0,))),
    ):
        for rows in ([first, conflict], [conflict, first]):
            with pytest.raises(BusinessRejected, match="CANCELLATION_CONFLICT"):
                cancellation_totals(ctx(A), rows)
            assert cancellation_totals(ctx(B), rows) == {}


def test_malformed_cancellation_fails_before_aggregation_only_in_own_store():
    first = event(A)
    for malformed in (
        replace(first, request=replace(first.request, order=ITEM)),
        replace(first, request=replace(first.request, version=0)),
        replace(first, request=replace(first.request, counts=[1])),
        replace(first, after=replace(first.after, remaining=[1])),
        replace(first, after=replace(first.after, remaining=(True,))),
        replace(first, after=replace(first.after, version=2.0)),
        replace(first, delta=-7000.0),
    ):
        with pytest.raises(BusinessRejected, match="CANCELLATION_CONFLICT"):
            cancellation_totals(ctx(A), [malformed])
        assert cancellation_totals(ctx(B), [malformed]) == {}


def test_mismatched_local_snapshot_and_invalid_day_do_not_enter_totals():
    row = event(A)
    for invalid in (replace(row, after=event(B).after), replace(row, day=None)):
        with pytest.raises(BusinessRejected, match="CANCELLATION_CONFLICT"):
            cancellation_totals(ctx(A), [invalid])
        assert cancellation_totals(ctx(B), [invalid]) == {}
