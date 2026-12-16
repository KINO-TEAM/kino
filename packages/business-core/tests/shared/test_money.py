"""금액 값 객체 (ADR-005: 정수 원 + KRW, 계산은 서버만)."""

import pytest

from restaurant.shared.money import Money, MoneyError


def test_won_amount_is_kept_as_integer_krw():
    money = Money.won(12000)

    assert money.amount == 12000
    assert money.currency == "KRW"


def test_zero_won_is_allowed():
    assert Money.won(0).amount == 0


@pytest.mark.parametrize("amount", [-1, -12000])
def test_negative_amount_is_rejected(amount):
    with pytest.raises(MoneyError):
        Money.won(amount)


@pytest.mark.parametrize("amount", [12000.0, 0.5, "12000", True, None])
def test_non_integer_amount_is_rejected(amount):
    with pytest.raises(MoneyError):
        Money.won(amount)


def test_currency_other_than_krw_is_rejected():
    with pytest.raises(MoneyError):
        Money(1000, "USD")


def test_adding_two_amounts_sums_won():
    assert Money.won(9000) + Money.won(3000) == Money.won(12000)


def test_multiplying_by_quantity_gives_line_amount():
    assert Money.won(9000) * 3 == Money.won(27000)


@pytest.mark.parametrize("quantity", [-1, 1.5, "2", True])
def test_multiplying_by_non_natural_quantity_is_rejected(quantity):
    with pytest.raises(MoneyError):
        Money.won(9000) * quantity


def test_sum_of_no_amounts_is_zero_won():
    assert Money.total([]) == Money.won(0)


def test_sum_of_amounts_is_their_total():
    assert Money.total([Money.won(1000), Money.won(2500), Money.won(0)]) == Money.won(3500)


def test_contract_shape_round_trips():
    money = Money.won(18000)

    assert money.to_contract() == {"amount": 18000, "currency": "KRW"}
    assert Money.from_contract({"amount": 18000, "currency": "KRW"}) == money


@pytest.mark.parametrize(
    "payload",
    [
        {"amount": 18000},
        {"amount": 18000, "currency": "KRW", "extra": 1},
        {"amount": 1.0, "currency": "KRW"},
        {"amount": 100, "currency": "usd"},
    ],
)
def test_contract_shape_with_wrong_fields_is_rejected(payload):
    with pytest.raises(MoneyError):
        Money.from_contract(payload)
