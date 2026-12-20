"""DISC-01 synthetic single-order pairs. No import, persistence or production contract."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import get_args
from uuid import UUID
from zoneinfo import ZoneInfo

from restaurant.integrations.public import Channel

SEOUL = ZoneInfo("Asia/Seoul")


@dataclass(frozen=True)
class Order:
    """Only artificial inputs. No address, raw identifier candidate or customer fields."""

    source: str
    verified_key: str | None
    total: int
    store: UUID
    channel: str
    at: datetime
    cutoff: time | None = None
    basis: str | None = None
    discounts: str | None = None
    cancellations: str | None = None

    def business_day(self) -> date | None:
        if self.cutoff is None or self.at.utcoffset() is None:
            return None
        local = self.at.astimezone(SEOUL)
        return local.date() - timedelta(days=int(local.time() < self.cutoff))


def comparison_scope(pos: Order, other: Order) -> str:
    """Rehearse one isolated pair after permission and source checks, never match by amount."""
    if (pos.source, other.source) != ("synthetic-pos", "synthetic-channel"):
        return "hold"
    if pos.channel not in get_args(Channel.__value__):
        return "hold"
    if pos.store != other.store or pos.channel != other.channel:
        return "hold"
    if pos.cutoff != other.cutoff or pos.business_day() is None:
        return "hold"
    if pos.business_day() != other.business_day():
        return "hold"
    for row in (pos, other):
        if (
            row.basis != "order_total_krw"
            or row.discounts != "no_discount"
            or row.cancellations != "no_cancellation"
        ):
            return "hold"
    if not (pos.verified_key or "").strip() or not (other.verified_key or "").strip():
        return "totals"
    return "order" if pos.verified_key == other.verified_key else "unmatched"
