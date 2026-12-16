"""메뉴 등록 입력 규칙 (계약 초안 v1 §2 MenuItem)."""

import pytest

from restaurant.catalog.domain.menu_item import MenuItemRules, NewMenuItem, SaleStatus
from restaurant.shared.money import Money


def test_new_menu_item_defaults_to_on_sale():
    item = NewMenuItem.create(name="불고기 피자", price=Money.won(18900))

    assert item.sale_status is SaleStatus.ON_SALE
    assert item.sort_order is None


def test_name_surrounding_spaces_are_trimmed():
    item = NewMenuItem.create(name="  콜라 1.25L  ", price=Money.won(2500))

    assert item.name == "콜라 1.25L"


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_blank_name_is_rejected(name):
    with pytest.raises(MenuItemRules.Invalid) as error:
        NewMenuItem.create(name=name, price=Money.won(1000))

    assert error.value.field == "name"


def test_name_of_40_characters_is_allowed():
    assert len(NewMenuItem.create(name="가" * 40, price=Money.won(1000)).name) == 40


def test_name_over_40_characters_is_rejected():
    with pytest.raises(MenuItemRules.Invalid) as error:
        NewMenuItem.create(name="가" * 41, price=Money.won(1000))

    assert error.value.field == "name"


def test_free_menu_item_is_allowed():
    assert NewMenuItem.create(name="단무지", price=Money.won(0)).price == Money.won(0)


def test_sold_out_can_be_registered():
    item = NewMenuItem.create(name="고구마 피자", price=Money.won(19900), sale_status="sold_out")

    assert item.sale_status is SaleStatus.SOLD_OUT


@pytest.mark.parametrize("status", ["hidden", "ON_SALE", ""])
def test_unknown_sale_status_is_rejected(status):
    with pytest.raises(MenuItemRules.Invalid) as error:
        NewMenuItem.create(name="콤보 피자", price=Money.won(1000), sale_status=status)

    assert error.value.field == "sale_status"


@pytest.mark.parametrize("sort_order", [-1, 1.5, True])
def test_invalid_sort_order_is_rejected(sort_order):
    with pytest.raises(MenuItemRules.Invalid) as error:
        NewMenuItem.create(name="콤보 피자", price=Money.won(1000), sort_order=sort_order)

    assert error.value.field == "sort_order"


def test_price_must_be_money():
    with pytest.raises(MenuItemRules.Invalid) as error:
        NewMenuItem.create(name="콤보 피자", price=18000)

    assert error.value.field == "price"
