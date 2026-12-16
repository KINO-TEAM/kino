"""영업일 계산. ADR-005 영업일 결정과 계약 초안 v1 §3 주문 목록을 따른다.

영업일은 한국 시간(Asia/Seoul)으로 매장 마감 시각 이전이면 전날이다.
마감 시각 기본값과 설정은 access 모듈에서 정하므로 여기서는 항상 인자로 받는다.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

STORE_TIMEZONE = ZoneInfo("Asia/Seoul")


class BusinessDateError(ValueError):
    """영업일 계산 입력이 규칙에 맞지 않는다."""


def business_date_of(ordered_at: datetime, cutoff: time) -> date:
    """서버가 찍은 주문 시각(시간대 포함)이 속한 영업일."""
    if ordered_at.tzinfo is None or ordered_at.utcoffset() is None:
        raise BusinessDateError("주문 시각에는 시간대가 있어야 해요.")
    if cutoff.tzinfo is not None:
        raise BusinessDateError("마감 시각은 한국 시간 HH:MM으로만 받아요.")
    if cutoff.second or cutoff.microsecond:
        raise BusinessDateError("마감 시각은 분 단위(HH:MM)예요.")
    local = ordered_at.astimezone(STORE_TIMEZONE)
    if local.time() < cutoff:
        return local.date() - timedelta(days=1)
    return local.date()
