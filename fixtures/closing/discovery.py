"""DISC-01 synthetic single-order pairs. No import, persistence or production contract."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import get_args
from uuid import UUID
from zoneinfo import ZoneInfo

from restaurant.integrations.public import Channel

SEOUL = ZoneInfo("Asia/Seoul")
DEMO_KEYS = frozenset({"synthetic-S01", "synthetic-S02"})


@dataclass(frozen=True)
class Order:
    """Only artificial inputs. No address, raw identifier candidate or customer fields."""

    source: str
    verified_key: str | None
    total: int | None
    store: UUID
    channel: str
    at: datetime
    independent: bool | None = None
    permitted: bool | None = None
    requires_reentry: bool | None = None
    cutoff: time | None = None
    basis: str | None = None
    discounts: str | None = None
    cancellations: str | None = None

    def business_day(self) -> date | None:
        if (
            not isinstance(self.cutoff, time)
            or self.cutoff.tzinfo is not None
            or not isinstance(self.at, datetime)
            or self.at.utcoffset() is None
        ):
            return None
        local = self.at.astimezone(SEOUL)
        return local.date() - timedelta(days=int(local.time() < self.cutoff))


def comparison_scope(pos: Order, other: Order) -> str:
    """Rehearse one isolated pair after permission and source checks, never match by amount."""
    if (pos.source, other.source) != ("synthetic-pos", "synthetic-channel"):
        return "hold"
    if pos.channel not in get_args(Channel.__value__):
        return "hold"
    if not isinstance(pos.store, UUID) or pos.store != other.store or pos.channel != other.channel:
        return "hold"
    day = pos.business_day()
    if day is None or pos.cutoff != other.cutoff or day != other.business_day():
        return "hold"
    for row in (pos, other):
        if (
            row.independent is not True
            or row.permitted is not True
            or row.requires_reentry is not False
            or type(row.total) is not int
            or row.total < 0
            or row.basis != "order_total_krw"
            or (row.verified_key is not None and not isinstance(row.verified_key, str))
        ):
            return "hold"
        if (row.verified_key or "").strip() and row.verified_key not in DEMO_KEYS:
            return "hold"
    # Synthetic labels describe amounts already supplied. No discount or refund is calculated.
    if pos.discounts != other.discounts or pos.discounts not in (
        "no_discount",
        "after_store_discount",
    ):
        return "hold"
    if pos.cancellations != other.cancellations or pos.cancellations not in (
        "no_cancellation",
        "partial_on_order_day",
    ):
        return "hold"
    if not (pos.verified_key or "").strip() or not (other.verified_key or "").strip():
        return "totals"
    return "order" if pos.verified_key == other.verified_key else "unmatched"
