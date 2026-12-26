"""Synthetic kitchen tickets and one ready intent per order in the first round."""

from dataclasses import dataclass
from uuid import UUID

from restaurant.shared.idempotency import BusinessRejected


@dataclass(frozen=True)
class Ticket:
    store: UUID
    order: UUID
    version: int
    state: str
    due: int | None = None
    actual: int | None = None
    attempts: int = 0
    notice: str = "idle"
    retry_at: int | None = None
    updated: int = 0
    requires_oven: bool = True
    # Linked order revision stays fixed as the kitchen version advances.
    revision: int | None = None


def current_ticket(tx, store: UUID, order: UUID) -> Ticket | None:
    row = tx.load(store, "ticket", order)
    if row is not None and (row.store, row.order) != (store, order):
        raise PermissionError
    return row


def save_ticket(tx, ticket: Ticket):
    tx.save(ticket.store, "ticket", ticket.order, ticket)


@dataclass(frozen=True)
class ReadyIntent:
    store: UUID
    order: UUID
    destination: str


def current_intent(tx, store: UUID, order: UUID) -> ReadyIntent | None:
    prior = tx.load(store, "ready-intent", (order, 1, "ready"))
    if prior is not None and (prior.store, prior.order) != (store, order):
        raise PermissionError
    return prior


def reserve(tx, intent: ReadyIntent, *, initial: bool):
    identity = (intent.order, 1, "ready")
    prior = current_intent(tx, intent.store, intent.order)
    if prior is not None:
        if prior != intent:
            raise BusinessRejected("MANUAL")
        return
    if not initial:
        raise BusinessRejected("NO_INTENT")
    tx.save(intent.store, "ready-intent", identity, intent)
    tx.enqueue(intent)
