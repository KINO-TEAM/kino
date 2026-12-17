from datetime import UTC, datetime, timedelta, timezone

import pytest
from restaurant.shared.clock import NaiveDatetimeError, to_kst, to_utc, utc_now


def test_utc_now_is_timezone_aware_utc():
    assert utc_now().utcoffset() == timedelta(0)


def test_to_kst_moves_to_next_day_after_15_utc():
    converted = to_kst(datetime(2026, 12, 16, 15, 0, tzinfo=UTC))
    assert converted.isoformat() == "2026-12-17T00:00:00+09:00"


def test_to_utc_keeps_the_same_instant():
    kst = datetime(2026, 12, 17, 0, 0, tzinfo=timezone(timedelta(hours=9)))
    assert to_utc(kst).isoformat() == "2026-12-16T15:00:00+00:00"


@pytest.mark.parametrize("convert", [to_kst, to_utc])
def test_datetime_without_timezone_is_rejected(convert):
    with pytest.raises(NaiveDatetimeError):
        convert(datetime(2026, 12, 16, 15, 0))
