"""Reserve on acceptance. Later linked movements belong to the kitchen transaction."""

from restaurant.inventory.public import stock
from restaurant.kitchen.public import current_ticket
from restaurant.workflows.order_changes import link_reservation
from restaurant.workflows.rehearsal import execute


def consume_event(session, event: stock.Event, key: str) -> stock.Movement:
    def linked(tx):
        return (
            tx.load(event.store, "sale", event.order) is not None
            or current_ticket(tx, event.store, event.order) is not None
        )

    def standalone(tx, store, actor):
        # After acceptance, a linked ticket and the corresponding reservation must move together.
        return event.kind == "accept" or (event.kind != "staff" and not linked(tx))

    def consume(tx, cmd):
        if cmd.kind == "accept" and linked(tx) and stock.previous(tx, cmd) is None:
            link_reservation(tx, cmd)
        return stock.apply(tx, cmd)

    return execute(session, "sim.stock.consume", event, key, consume, authorize=standalone)
