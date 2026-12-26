"""Read-only load evidence for a confirmed set of synthetic orders."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from restaurant.shared.clock import to_utc


@dataclass(frozen=True)
class KitchenLoad:
    observed_at: datetime
    pies: int
    estimated_packing: int
    longest_wait: timedelta | None


def read_load(
    book, waiting_since: dict[tuple[UUID, UUID], datetime], *, confirmed: bool
) -> KitchenLoad | None:
    """Missing evidence is unknown. A notification alone is not staff completion."""
    starts = dict(waiting_since)
    now, tickets = book.ticket_counts(starts, confirmed=confirmed)
    if tickets is None:
        return None
    pies = estimated = 0
    longest = None
    for key, (stage, count) in tickets.items():
        if not count:
            continue
        since = to_utc(starts[key])
        if since > now:
            return None
        if stage == "estimated_packing":
            estimated += count
        else:
            pies += count
        wait = now - since
        longest = wait if longest is None else max(longest, wait)
    return KitchenLoad(now, pies, estimated, longest)


@dataclass(frozen=True)
class Pressure:
    load: KitchenLoad
    level: str
    busy_for: timedelta
    valid_until: datetime

    def suggest(self, *, at: datetime, enabled: bool, rejected: bool) -> str | None:
        if enabled is not True or rejected is not False or self.level != "busy":
            return None
        if not self.load.observed_at <= to_utc(at) < self.valid_until:
            return None
        return "consider_pause" if self.busy_for >= timedelta(minutes=10) else "extend"


class PressureMonitor:
    """One authorized feed. The caller specifies its sampling tolerance."""

    def __init__(self, book, *, max_gap: timedelta):
        if not timedelta() < max_gap < timedelta(minutes=10):
            raise ValueError("sampling interval")
        self._book = book
        self._gap = max_gap
        self._last = self._start = None

    def observe(self, waiting_since, *, confirmed: bool) -> Pressure | None:
        last, start = self._last, self._start
        self._last = self._start = None
        load = read_load(self._book, waiting_since, confirmed=confirmed)
        if load is None or (last is not None and load.observed_at < last):
            return None
        now = self._last = load.observed_at
        total = load.pies + load.estimated_packing
        if total < 6:
            return Pressure(load, "light" if total < 3 else "normal", timedelta(), now + self._gap)
        self._start = start if start and last and now - last <= self._gap else now
        elapsed = now - self._start
        return Pressure(load, "busy", elapsed, now + self._gap)
