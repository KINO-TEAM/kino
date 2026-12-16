"""Column rules that do not need a database."""

from datetime import UTC, datetime

import pytest
from restaurant.shared.clock import NaiveDatetimeError
from restaurant.shared.db import MoneyWon, UtcDateTime
from restaurant.shared.money import Money


def test_utc_datetime_rejects_value_without_timezone():
    with pytest.raises(NaiveDatetimeError):
        UtcDateTime().process_bind_param(datetime(2026, 12, 16), None)


def test_utc_datetime_passes_null_and_aware_values():
    at = datetime(2026, 12, 16, tzinfo=UTC)
    assert UtcDateTime().process_bind_param(None, None) is None
    assert UtcDateTime().process_bind_param(at, None) == at


@pytest.mark.parametrize("value", [1000, 1000.5, True, "1000"])
def test_money_column_accepts_only_money(value):
    with pytest.raises(TypeError):
        MoneyWon().process_bind_param(value, None)


def test_money_column_stores_integer_won():
    assert MoneyWon().process_bind_param(Money.won(12000), None) == 12000
    assert MoneyWon().process_result_value(12000, None) == Money.won(12000)
