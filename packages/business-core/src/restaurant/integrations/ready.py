"""K3 local delivery simulator. Outcome is a fixture, never a live transport."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID

from restaurant.shared.idempotency import BusinessRejected


@dataclass(frozen=True)
class Delivery:
    store: UUID
    order: UUID
    destination: str
    status: str
    attempts: tuple[str, ...] = ()
    retry_at: datetime | None = None


def _can_retry(current: Delivery, attempt: int, now: datetime) -> bool:
    return (
        current.status == "retry"
        and attempt < 4
        and current.retry_at is not None
        and now >= current.retry_at
    )


def hold_redirect(tx, store, order, destination, action, attempt):
    """Freeze only a currently eligible retry or lookup, never a stale command."""
    identity = (order, 1, destination, "ready")
    prior = tx.load(store, "ready-delivery", identity)
    if not prior:
        return
    if (prior.store, prior.order, prior.destination) != (store, order, destination):
        raise PermissionError
    if len(prior.attempts) != attempt:
        return
    lookup = action == "reconcile" and prior.status == "unknown"
    retry = action == "retry" and _can_retry(prior, attempt, tx.now)
    if not (lookup or retry):
        return
    tx.save(store, "ready-delivery", identity, replace(prior, status="manual", retry_at=None))
    tx.enqueue((store, order, destination, "check-ready"))


def advance(tx, store, order, destination, action, attempt):
    identity = (order, 1, destination, "ready")
    prior = tx.load(store, "ready-delivery", identity)
    if prior and (prior.store, prior.order, prior.destination) != (store, order, destination):
        raise PermissionError
    initial = action in ("staff", "timer")
    if initial and prior:
        return prior
    if not initial and (not prior or len(prior.attempts) != attempt):
        raise BusinessRejected("STALE_ATTEMPT")
    current = prior or Delivery(store, order, destination, "internal")
    if destination == "internal":
        if not initial:
            raise BusinessRejected("INTERNAL")
        result = current
    else:
        if action == "reconcile":
            if current.status != "unknown":
                raise BusinessRejected("NOT_UNKNOWN")
        elif action == "retry":
            if not _can_retry(current, attempt, tx.now):
                raise BusinessRejected("NO_RETRY")
        elif not initial:
            raise BusinessRejected("INVALID_ACTION")
        outcome = tx.settings["outcome"]
        if action != "reconcile":
            current = replace(current, attempts=(*current.attempts, outcome))
        n = len(current.attempts)
        retry_at = None
        if outcome == "confirmed":
            status = "sent"
        elif outcome == "not_delivered" and n < 4:
            status = "retry"
            jitter = tx.settings["jitter"]
            if not 0 <= jitter < 1:
                raise ValueError("jitter")
            retry_at = tx.now + timedelta(seconds=2 ** (n - 1) + jitter)
        elif outcome == "lost" and action != "reconcile":
            status = "unknown"
        else:
            status = "manual"
        result = replace(current, status=status, retry_at=retry_at)
        if status == "manual":
            tx.enqueue((store, order, destination, "check-ready"))
    tx.save(store, "ready-delivery", identity, result)
    return result
