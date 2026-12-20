import pytest
from restaurant.catalog.domain.options import NewOption, NewOptionGroup, OptionError, PriceRule
from restaurant.shared.money import Money


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", "  "),
        ("name", "가" * 41),
        ("price_delta", -1),
        ("sale_status", "hidden"),
        ("max_quantity", 0),
        ("max_quantity", 11),
        ("max_quantity", True),
    ],
)
def test_bad_option_reports_field(field, value):
    data = {"name": "치즈", "price_delta": Money.won(0), field: value}
    with pytest.raises(OptionError) as err:
        NewOption(**data)
    assert err.value.field == field and str(err.value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", "가" * 41),
        ("price_rule", "avg"),
        ("min_select", -1),
        ("min_select", 2),
        ("max_select", 0),
        ("max_select", 2),
        ("max_select", True),
        ("options", []),
        ("sort_order", -1),
    ],
)
def test_bad_group_reports_field(field, value):
    data = {
        "name": "도우",
        "min_select": 0,
        "max_select": 1,
        "options": [NewOption("기본", Money.won(0))],
        field: value,
    }
    with pytest.raises(OptionError) as err:
        NewOptionGroup.create(**data)
    assert err.value.field == field and str(err.value)


def test_group_accepts_full_capacity_and_sold_out_option():
    options = [NewOption(" 치즈 ", Money.won(1000), max_quantity=10, sale_status="sold_out")]
    group = NewOptionGroup.create(
        name=" 토핑 ", min_select=10, max_select=10, options=options, price_rule="max"
    )
    assert group.name == "토핑" and group.options[0].name == "치즈"
    assert group.price_rule is PriceRule.MAX
