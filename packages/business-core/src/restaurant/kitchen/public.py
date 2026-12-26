"""One synthetic ready intent per order in the first fulfillment round."""

from dataclasses import dataclass
from uuid import UUID

from restaurant.shared.idempotency import BusinessRejected


@dataclass(frozen=True)
class ReadyIntent:
    store: UUID
    order: UUID
    destination: str


def reserve(tx, intent: ReadyIntent, *, initial: bool):
    identity = (intent.order, 1, "ready")
    prior = tx.load(intent.store, "ready-intent", identity)
    if prior is not None:
        if prior != intent:
            raise BusinessRejected("MANUAL")
        return
    if not initial:
        raise BusinessRejected("NO_INTENT")
    tx.save(intent.store, "ready-intent", identity, intent)
    tx.enqueue(intent)
