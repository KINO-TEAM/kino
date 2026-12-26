"""영업일 계산 (ADR-005 영업일, 계약 초안 v1 §3 주문 목록).

마감 시각 기본값(임시 05:00)은 access 모듈에서 정하므로 여기서는 항상 값을 넘긴다.
"""

import json
from datetime import UTC, date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest
from restaurant.orders.domain.business_date import BusinessDateError, business_date_of

KST = timezone(timedelta(hours=9))
CUTOFF_5AM = time(5, 0)


def kst(year, month, day, hour, minute=0, second=0, microsecond=0):
    return datetime(year, month, day, hour, minute, second, microsecond, tzinfo=KST)


def test_order_after_cutoff_belongs_to_that_calendar_day():
    assert business_date_of(kst(2026, 12, 16, 18, 30), CUTOFF_5AM) == date(2026, 12, 16)


def test_order_after_midnight_before_cutoff_belongs_to_previous_day():
    assert business_date_of(kst(2026, 12, 17, 1, 30), CUTOFF_5AM) == date(2026, 12, 16)


def test_order_just_before_cutoff_belongs_to_previous_day():
    ordered_at = kst(2026, 12, 17, 4, 59, 59, 999999)

    assert business_date_of(ordered_at, CUTOFF_5AM) == date(2026, 12, 16)


def test_order_exactly_at_cutoff_starts_new_business_day():
    assert business_date_of(kst(2026, 12, 17, 5, 0), CUTOFF_5AM) == date(2026, 12, 17)


def test_midnight_cutoff_means_calendar_date_in_korea():
    assert business_date_of(kst(2026, 12, 17, 0, 0), time(0, 0)) == date(2026, 12, 17)


def test_utc_server_time_is_judged_in_korean_time():
    # 2026-12-16 16:30Z = 2026-12-17 01:30 KST -> 마감 05:00 전이라 16일 영업일
    ordered_at = datetime(2026, 12, 16, 16, 30, tzinfo=UTC)

    assert business_date_of(ordered_at, CUTOFF_5AM) == date(2026, 12, 16)


def test_utc_time_on_same_utc_day_can_be_next_korean_business_day():
    # 2026-12-16 21:00Z = 2026-12-17 06:00 KST -> 17일 영업일
    ordered_at = datetime(2026, 12, 16, 21, 0, tzinfo=UTC)

    assert business_date_of(ordered_at, CUTOFF_5AM) == date(2026, 12, 17)


def test_month_and_year_boundaries_roll_back_correctly():
    assert business_date_of(kst(2027, 1, 1, 2, 0), CUTOFF_5AM) == date(2026, 12, 31)


def test_naive_time_is_rejected():
    with pytest.raises(BusinessDateError):
        business_date_of(datetime(2026, 12, 16, 18, 30), CUTOFF_5AM)


def test_cutoff_with_timezone_is_rejected():
    with pytest.raises(BusinessDateError):
        business_date_of(kst(2026, 12, 16, 18, 30), time(5, 0, tzinfo=KST))


def test_cutoff_with_seconds_is_rejected():
    # 계약은 HH:MM 이므로 초 단위 마감 시각은 받지 않는다
    with pytest.raises(BusinessDateError):
        business_date_of(kst(2026, 12, 16, 18, 30), time(5, 0, 30))


def test_pos_mock_examples_match_core_cutoffs():
    directory = Path(__file__).resolve().parents[4] / "fixtures" / "mvp"
    profiles = json.loads((directory / "store-hours.json").read_text())
    shift = json.loads((directory / "shift.json").read_text())
    assert profiles["shift"]["storeId"] == shift["store_id"]
    for name, stamp, expected in profiles["examples"]:
        profile = profiles[name]
        assert profile["timeZone"] == "Asia/Seoul"
        cutoff = time.fromisoformat(profile["cutoff"])
        assert business_date_of(datetime.fromisoformat(stamp), cutoff).isoformat() == expected
