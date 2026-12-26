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
