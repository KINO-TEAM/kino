"""Consume confirmed synthetic events, without modifying tickets or sale status."""

from restaurant.inventory.public import stock
from restaurant.workflows.rehearsal import execute


def consume_event(session, event: stock.Event, key: str) -> stock.Movement:
    return execute(session, "sim.stock.consume", event, key, stock.apply)
