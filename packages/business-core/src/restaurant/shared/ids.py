"""업무 식별자. 규칙은 ADR-005: UUIDv7을 앱이 만든다."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from restaurant.shared.clock import Clock, to_utc, utc_now

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MILLISECOND = timedelta(milliseconds=1)


def new_id(*, clock: Clock = utc_now) -> UUID:
    """RFC 9562 UUIDv7. Python 3.12와 PostgreSQL 17에는 기본 함수가 없다.

    밀리초 단위로만 시간순이다. 같은 밀리초 안의 순서는 보장하지 않으므로
    업무 순서가 필요하면 시각이나 순번 칸을 따로 둔다.
    """
    milliseconds = (to_utc(clock()) - _EPOCH) // _MILLISECOND
    value = milliseconds << 80
    value |= 0x7 << 76  # version
    value |= secrets.randbits(12) << 64
    value |= 0b10 << 62  # RFC variant
    value |= secrets.randbits(62)
    return UUID(int=value)
