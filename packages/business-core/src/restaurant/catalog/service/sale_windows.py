"""Decisions for a trusted catalog host. No implicit writes or platform calls."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from restaurant.catalog.service.offers import Offer
from restaurant.shared.clock import to_kst, to_utc
from restaurant.shared.idempotency import BusinessRejected


@dataclass(frozen=True)
class SoldOutWindow:
    offer: Offer
    due: datetime | None

    def due_for(self, current: Offer, now: datetime) -> bool:
        if self.offer.store != current.store:
            raise PermissionError
        return (
            self.offer == current
            and current.status == "sold_out"
            and self.due is not None
            and to_utc(now) >= self.due
        )


def sold_out_window(
    offer: Offer, now: datetime, cutoff: time, mode: str = "manual", until: datetime | None = None
) -> SoldOutWindow:
    if (
        offer.status != "sold_out"
        or mode not in ("manual", "today", "until")
        or (mode == "until") != (until is not None)
    ):
        raise BusinessRejected("INVALID_TARGET")
    due = None
    if mode == "today":
        local = to_kst(now)
        end = datetime.combine(local.date(), cutoff, tzinfo=local.tzinfo)
        due = to_utc(end + timedelta(days=int(local >= end)))
    elif until is not None:
        due = to_utc(until)
        if due <= to_utc(now):
            raise BusinessRejected("INVALID_TARGET")
    return SoldOutWindow(offer, due)


@dataclass(frozen=True)
class ChannelResult:
    """Outcome reported by a trusted channel adapter for one committed offer."""

    offer: Offer
    channel: str
    size: str
    state: str


def delivery_action(current: Offer, channel: str, size: str, result: ChannelResult | None) -> str:
    if result is None:
        return "recheck"
    if result.offer.store != current.store:
        raise PermissionError
    if (
        not channel.strip()
        or not size.strip()
        or (result.offer, result.channel, result.size) != (current, channel, size)
    ):
        return "recheck"
    return {"applied": "keep", "failed": "retry", "unsupported": "manual"}.get(
        result.state, "recheck"
    )
