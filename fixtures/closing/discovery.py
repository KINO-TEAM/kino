"""DISC-01 synthetic single-order pairs. No import, persistence or production contract."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import get_args
from uuid import UUID
from zoneinfo import ZoneInfo

from restaurant.integrations.public import Channel

SEOUL = ZoneInfo("Asia/Seoul")
DEMO_KEYS = frozenset({"synthetic-S01", "synthetic-S02"})


# Equally valid rehearsal inputs only. D02 is not a choice made by this mock.
DEMO_DISCOUNTS = ("no_discount", "after_store_discount", "after_platform_coupon")
DEMO_CANCELLATIONS = ("no_cancellation", "partial_on_order_day", "partial_on_cancel_day")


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

    def valid_cutoff(self) -> bool:
        return (
            isinstance(self.cutoff, time)
            and self.cutoff.tzinfo is None
            and self.cutoff.second == 0
            and self.cutoff.microsecond == 0
        )

    def business_day(self) -> date | None:
        if (
            not self.valid_cutoff()
            or not isinstance(self.at, datetime)
            or self.at.utcoffset() is None
        ):
            return None
        local = self.at.astimezone(SEOUL)
        return local.date() - timedelta(days=int(local.time() < self.cutoff))


@dataclass(frozen=True)
class Decision:
    scope: str
    reason: str


def assess(pos: Order, other: Order) -> Decision:
    """Explain the first blocking condition without exposing identifiers."""
    pair = (pos, other)
    if (pos.source == other.source and pos.source in ("synthetic-pos", "synthetic-channel")) or any(
        row.independent is False for row in pair
    ):
        return Decision("stop", "duplicate_source")
    if any(row.permitted is False for row in pair):
        return Decision("stop", "not_permitted")
    if any(row.requires_reentry is True for row in pair):
        return Decision("stop", "reentry")
    if (pos.source, other.source) != ("synthetic-pos", "synthetic-channel") or any(
        row.independent is not True for row in pair
    ):
        return Decision("hold", "source")
    if any(row.permitted is not True for row in pair):
        return Decision("hold", "permission")
    if any(row.requires_reentry is not False for row in pair):
        return Decision("hold", "reentry_unknown")
    if not isinstance(pos.store, UUID) or pos.store != other.store:
        return Decision("hold", "store")
    if pos.channel not in get_args(Channel.__value__) or pos.channel != other.channel:
        return Decision("hold", "channel")
    if not all(row.valid_cutoff() for row in pair) or pos.cutoff != other.cutoff:
        return Decision("hold", "cutoff")
    day = pos.business_day()
    if day is None or day != other.business_day():
        return Decision("hold", "business_day")
    for row in pair:
        if type(row.total) is not int or row.total < 0:
            return Decision("hold", "amount")
        if row.basis != "order_total_krw":
            return Decision("hold", "basis")
        if row.verified_key is not None and (
            not isinstance(row.verified_key, str)
            or (row.verified_key.strip() and row.verified_key not in DEMO_KEYS)
        ):
            return Decision("hold", "unverified_key")
    # Synthetic labels describe amounts already supplied. No discount or refund is calculated.
    if pos.discounts != other.discounts or pos.discounts not in DEMO_DISCOUNTS:
        return Decision("hold", "discounts")
    if pos.cancellations != other.cancellations or pos.cancellations not in DEMO_CANCELLATIONS:
        return Decision("hold", "cancellations")
    if not all((row.verified_key or "").strip() for row in pair):
        return Decision("totals", "no_common_key")
    if pos.verified_key != other.verified_key:
        return Decision("unmatched", "different_keys")
    return Decision("order", "same_key")


def comparison_scope(pos: Order, other: Order) -> str:
    return assess(pos, other).scope
