"""서버 시각. 규칙은 ADR-005: 서버가 찍고, 시간대 없는 시각은 받지 않는다."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")

# 테스트에서 고정 시각을 넣을 수 있게 서비스는 Clock을 인자로 받는다.
Clock = Callable[[], datetime]


class NaiveDatetimeError(ValueError):
    """시간대가 없는 시각이라 어느 순간인지 알 수 없다."""


def utc_now() -> datetime:
    return datetime.now(UTC)


def _require_aware(value: datetime) -> datetime:
    if value.utcoffset() is None:
        raise NaiveDatetimeError("시각에는 시간대가 있어야 해요.")
    return value


def to_utc(value: datetime) -> datetime:
    return _require_aware(value).astimezone(UTC)


def to_kst(value: datetime) -> datetime:
    return _require_aware(value).astimezone(KST)
