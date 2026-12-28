from dataclasses import replace
from uuid import uuid4

import pytest
from restaurant.orders.domain.snapshots import (
    Adjustment,
    ItemSnapshot,
    OptionSnapshot,
    OrderSnapshot,
)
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


def test_frozen_sum_and_max_options_are_reversed_once_with_both_discounts():
    from restaurant.orders.public import cancellation_price

    base = snapshot()
    group = uuid4()
    pizza = replace(
        base.items[0],
        options=(
            OptionSnapshot(uuid4(), "토핑", "sum", uuid4(), "치즈", Money.won(500), 2),
            OptionSnapshot(group, "반반", "max", uuid4(), "A", Money.won(700), 1),
            OptionSnapshot(group, "반반", "max", uuid4(), "B", Money.won(900), 1),
        ),
    )
    original = replace(base, items=(pizza, base.items[1]))
    assert pizza.unit_price.amount == 12900
    first = cancellation_price(original, (3, 1), (1, 0), (0, None))
    rest = cancellation_price(original, (2, 1), (2, 1), (0, None))
    full = cancellation_price(original, (3, 1), (3, 1), (0, None))
    assert first == 11900 - 1000 * 11900 // 42699
    assert first + rest == full == original.total.amount == 41699
