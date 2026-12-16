"""주문 금액 계산과 항목 스냅샷 (계약 초안 v1 §3, TDD 필수 영역).

메뉴 정보는 catalog 공개 서비스 get_orderable_items의 결과 모양(OrderableItem)으로만 받는다.
"""

from uuid import UUID

import pytest

from restaurant.orders.domain.pricing import (
    MenuItemNotFound,
    MenuItemSoldOut,
    OrderableItem,
    OrderInputInvalid,
    OrderLineRequest,
    price_order,
)
from restaurant.shared.money import Money

PEPPERONI = UUID("00000000-0000-7000-8000-000000000001")
COLA = UUID("00000000-0000-7000-8000-000000000002")
SWEET_POTATO = UUID("00000000-0000-7000-8000-000000000003")
UNKNOWN = UUID("00000000-0000-7000-8000-0000000000ff")

MENU = {
    PEPPERONI: OrderableItem(name="페퍼로니 피자", price=Money.won(17900), on_sale=True),
    COLA: OrderableItem(name="콜라 1.25L", price=Money.won(2500), on_sale=True),
    SWEET_POTATO: OrderableItem(name="고구마 피자", price=Money.won(19900), on_sale=False),
}


def line(menu_item_id, quantity):
    return OrderLineRequest(menu_item_id=menu_item_id, quantity=quantity)


def test_line_total_is_unit_price_times_quantity():
    priced = price_order([line(PEPPERONI, 2)], MENU)

    assert priced.lines[0].line_total == Money.won(35800)


def test_order_total_is_sum_of_line_totals():
    priced = price_order([line(PEPPERONI, 2), line(COLA, 3)], MENU)

    assert priced.total == Money.won(17900 * 2 + 2500 * 3)


def test_lines_snapshot_name_and_unit_price_at_order_time():
    priced = price_order([line(COLA, 1)], MENU)
    snapshot = priced.lines[0]

    assert (snapshot.menu_item_id, snapshot.name, snapshot.unit_price, snapshot.quantity) == (
        COLA,
        "콜라 1.25L",
        Money.won(2500),
        1,
    )


def test_menu_change_after_pricing_does_not_change_snapshot():
    menu = dict(MENU)
    priced = price_order([line(COLA, 2)], menu)

    menu[COLA] = OrderableItem(name="콜라 1.5L", price=Money.won(3000), on_sale=True)

    assert priced.lines[0].name == "콜라 1.25L"
    assert priced.total == Money.won(5000)


def test_same_menu_on_two_lines_stays_two_lines():
    priced = price_order([line(PEPPERONI, 1), line(PEPPERONI, 2)], MENU)

    assert [snapshot.quantity for snapshot in priced.lines] == [1, 2]
    assert priced.total == Money.won(17900 * 3)


def test_line_order_follows_request_order():
    priced = price_order([line(COLA, 1), line(PEPPERONI, 1)], MENU)

    assert [snapshot.menu_item_id for snapshot in priced.lines] == [COLA, PEPPERONI]


def test_free_item_adds_nothing_to_total():
    menu = {**MENU, UNKNOWN: OrderableItem(name="피클", price=Money.won(0), on_sale=True)}

    assert price_order([line(UNKNOWN, 5), line(COLA, 1)], menu).total == Money.won(2500)


def test_order_without_lines_is_rejected():
    with pytest.raises(OrderInputInvalid) as error:
        price_order([], MENU)

    assert error.value.field == "items"


@pytest.mark.parametrize("quantity", [1, 99])
def test_quantity_within_1_to_99_is_allowed(quantity):
    assert price_order([line(COLA, quantity)], MENU).lines[0].quantity == quantity


@pytest.mark.parametrize("quantity", [0, -1, 100, 1.5, True, "2"])
def test_quantity_outside_1_to_99_is_rejected(quantity):
    with pytest.raises(OrderInputInvalid) as error:
        price_order([line(COLA, quantity)], MENU)

    assert error.value.field == "items[0].quantity"


def test_unknown_menu_items_are_all_reported():
    with pytest.raises(MenuItemNotFound) as error:
        price_order([line(UNKNOWN, 1), line(COLA, 1), line(UNKNOWN, 2)], MENU)

    assert error.value.menu_item_ids == (UNKNOWN,)


def test_sold_out_menu_items_are_reported():
    with pytest.raises(MenuItemSoldOut) as error:
        price_order([line(SWEET_POTATO, 1), line(COLA, 1)], MENU)

    assert error.value.menu_item_ids == (SWEET_POTATO,)
    assert error.value.names == ("고구마 피자",)
