from dataclasses import replace
from uuid import uuid4

import pytest
from restaurant.orders.domain.snapshots import Adjustment, ItemSnapshot, OrderSnapshot
from restaurant.shared.idempotency import BusinessRejected
from restaurant.shared.money import Money


def snapshot():
    pizza = ItemSnapshot(uuid4(), "피자", Money.won(11000), 3)
    pasta = ItemSnapshot(uuid4(), "파스타", Money.won(7000), 1)
    return OrderSnapshot(
        uuid4(),
        (pizza, pasta),
        (
            Adjustment("discount", "피자 할인", Money.won(3001)),
            Adjustment("discount", "매장 할인", Money.won(1000)),
        ),
    )


def test_discounted_cancellations_telescope_across_repeated_and_mixed_partial_returns():
    from restaurant.orders.public import cancellation_price

    original = snapshot()

    def price(available, counts):
        return cancellation_price(original, available, counts, (0, None))

    first = price((3, 1), (1, 0))
    assert first == 10000 - 1000 * 10000 // 36999
    middle = price((2, 1), (0, 1))
    assert first + middle == price((3, 1), (1, 1))
    last = price((2, 0), (2, 0))
    assert first + middle + last == original.total.amount == 35999
    assert price((3, 1), (3, 1)) == 35999


@pytest.mark.parametrize("targets", [None, (), (2, None), (False, None)])
def test_ambiguous_discount_and_fees_require_owner_review(targets):
    from restaurant.orders.public import cancellation_price

    original = snapshot()
    with pytest.raises(BusinessRejected, match="DISCOUNT_REVIEW"):
        cancellation_price(original, (3, 1), (1, 0), targets)
    fee = Adjustment("delivery_fee", "배달", Money.won(1000))
    with pytest.raises(BusinessRejected, match="DISCOUNT_REVIEW"):
        cancellation_price(replace(original, adjustments=(fee,)), (3, 1), (1, 0), (None,))
