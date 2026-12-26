"""Consume confirmed synthetic events, without modifying tickets or sale status."""

from restaurant.inventory.public import stock
from restaurant.workflows.rehearsal import execute


def consume_event(session, event: stock.Event, key: str) -> stock.Movement:
    def standalone(tx, store, actor):
        # After acceptance, a linked ticket and the corresponding reservation must move together.
        return event.kind == "accept" or (
            tx.load(store, "sale", event.order) is None
            and tx.load(store, "ticket", event.order) is None
        )

    return execute(session, "sim.stock.consume", event, key, stock.apply, authorize=standalone)
