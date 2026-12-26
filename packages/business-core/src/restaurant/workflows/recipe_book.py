"""SIM-30 recipe commands for authenticated rehearsal sessions."""

from restaurant.inventory.public import Recipe, Requirements, Selection, pin, save_recipe
from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows.order_changes import _variant
from restaurant.workflows.rehearsal import execute


def publish(session, recipe: Recipe, key: str) -> Recipe:
    return execute(session, "sim.recipe.publish", recipe, key, save_recipe)


def _pin_order(tx, selection):
    store, order = selection.store, selection.order
    sale = tx.load(store, "sale", order)
    if sale is not None and tx.load(store, "requirements", order) is None:
        snapshot = sale.order.snapshot
        if (snapshot.store_id, sale.order.order) != (store, order):
            raise PermissionError
        if sale.order.version != selection.revision or sale.selection != selection:
            raise BusinessRejected("REVISION")
        # Use the same option-aware lookup as additions, only on the initial pin.
        lines = tuple((*_variant(tx, store, item), item.quantity) for item in snapshot.items)
        if lines != selection.lines:
            raise BusinessRejected("MISSING_RECIPE")
    return pin(tx, selection)


def freeze(session, selection: Selection, key: str) -> Requirements:
    return execute(session, "sim.recipe.pin", selection, key, _pin_order)
