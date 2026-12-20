"""POS에서 확정한 구성으로 계산한다. 이름·가격은 요청 본문에서 받지 않는다."""

from dataclasses import replace
from uuid import UUID

import pytest
from restaurant.orders.domain.pricing import OrderInputInvalid
from restaurant.orders.domain.snapshots import (
    Adjustment,
    ItemSnapshot,
    OptionSnapshot,
    OrderSnapshot,
)
from restaurant.shared.money import Money


def option(group, key, amount, quantity=1, rule="sum"):
    return OptionSnapshot(
        UUID(int=group), "토핑", rule, UUID(int=key), "치즈", Money.won(amount), quantity
    )


def line(*options, quantity=1):
    return ItemSnapshot(UUID(int=100), "반반", Money.won(20900), quantity, tuple(options))


def test_half_and_half_uses_highest_delta_once_and_adds_regular_extras():
    pizza = line(
        option(1, 1, 1000, 2, "max"), option(1, 2, 500, 1, "max"), option(2, 3, 500, 2), quantity=2
    )
    assert pizza.unit_price == Money.won(22900)
    assert pizza.line_total == Money.won(45800)


def test_same_menu_can_appear_twice_with_distinct_options():
    order = OrderSnapshot(
        UUID(int=9),
        (line(), line(option(3, 5, 100))),
        (
            Adjustment("discount", "포장 할인", Money.won(3000)),
            Adjustment("packaging_fee", "포장", Money.won(500)),
        ),
    )
    assert order.items_total == Money.won(41900)
    assert order.total == Money.won(39400)


@pytest.mark.parametrize("qty", [0, 100, True, 1.5])
def test_item_rejects_invalid_quantity(qty):
    with pytest.raises(OrderInputInvalid):
        line(quantity=qty)


@pytest.mark.parametrize(
    "options",
    [
        (option(1, 1, 100), option(2, 1, 500)),
        (option(1, 1, 100, rule="max"), option(1, 2, 500)),
    ],
)
def test_ambiguous_options_are_rejected(options):
    with pytest.raises(OrderInputInvalid):
        line(*options)


@pytest.mark.parametrize("kwargs", [{"rule": "other"}, {"quantity": 0}, {"quantity": True}])
def test_bad_option_is_rejected(kwargs):
    with pytest.raises(OrderInputInvalid):
        option(1, 1, 500, **kwargs)


def test_empty_order_and_over_discount_are_rejected():
    with pytest.raises(OrderInputInvalid):
        OrderSnapshot(UUID(int=9), ())
    with pytest.raises(OrderInputInvalid):
        OrderSnapshot(UUID(int=9), (line(),), (Adjustment("discount", "할인", Money.won(20901)),))
    assert OrderSnapshot(
        UUID(int=9), (line(),), (Adjustment("discount", "할인", Money.won(20900)),)
    ).total == Money.won(0)


@pytest.mark.parametrize("invalid", ["", "   ", "가" * 41])
def test_invalid_snapshot_labels(invalid):
    with pytest.raises(OrderInputInvalid):
        replace(line(), name=invalid)
    with pytest.raises(OrderInputInvalid):
        replace(option(1, 1, 0), name=invalid)
    with pytest.raises(OrderInputInvalid):
        replace(option(1, 1, 0), option_group_name=invalid)


def test_pos_snapshot_limits():
    assert replace(line(), name="가" * 40).name == "가" * 40
    assert option(1, 1, 0, quantity=10).quantity == 10
    with pytest.raises(OrderInputInvalid):
        option(1, 1, 0, quantity=11)


def test_snapshot_rejects_totals_beyond_bigint_before_writing():
    maximum = Money.won(2**63 - 1)
    item = ItemSnapshot(UUID(int=1), "한도", maximum, 1)
    assert OrderSnapshot(UUID(int=1), (item,)).total == maximum
    with pytest.raises(OrderInputInvalid):
        OrderSnapshot(UUID(int=1), (item, line()))
    with pytest.raises(OrderInputInvalid):
        OrderSnapshot(UUID(int=1), (item,), (Adjustment("other_fee", "추가", Money.won(1)),))
