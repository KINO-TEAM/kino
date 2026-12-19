"""Coordinate catalog and orders within the same store transaction (ADR-015)."""

from dataclasses import dataclass
from uuid import UUID

from restaurant.access.public import AuthenticatedUser, Permission, StoreAccess, run_write
from restaurant.catalog.public import get_orderable_items
from restaurant.orders.public import calculate, quote, save
from restaurant.shared.idempotency import (
    BusinessRejected,
    InputHasher,
    WriteContract,
    WriteOutcome,
    WriteRequest,
)

_COMMON = {
    "order_no",
    "status",
    "channel",
    "ordered_at",
    "business_date",
    "total.amount",
    "total.currency",
}
_CREATE = WriteContract(
    "orders.order.create",
    {1: frozenset(_COMMON | {"id", "version"})},
    {
        ("orders.order.placed", 1): frozenset(
            _COMMON
            | {
                "order_id",
                "fulfillment_type",
                "items.menu_item_id",
                "items.name",
                "items.quantity",
                "items.option_names",
            }
        )
    },
)


def _snapshot(ctx, data, *, preview):
    # This repository only stores POS lines. Never drop a requested fulfilment or a note.
    defaults = {
        "fulfillment_type": "takeout",
        "payment_status": "unpaid",
        "utensils_needed": False,
        "adjustments": [],
    }
    for key, value in data.items():
        if key == "items" or (preview and key == "memo"):
            continue
        if key not in defaults or value != defaults[key]:
            raise BusinessRejected("ORDER_FIELDS_UNSUPPORTED")
    items = data["items"]
    ids = list(dict.fromkeys(UUID(item["menu_item_id"]) for item in items))
    catalog = get_orderable_items(ctx, ids)
    return calculate(ctx, items, catalog), ids, catalog


@dataclass(frozen=True)
class OrderService:
    access: StoreAccess
    user: AuthenticatedUser
    store_id: UUID

    def quote(self, data: dict) -> dict:
        with self.access.open(self.user, self.store_id, Permission.ORDER_CREATE) as ctx:
            snapshot, _, _ = _snapshot(ctx, data, preview=True)
            return quote(snapshot)

    def create(
        self, data: dict, *, key: str, correlation_id: UUID, hasher: InputHasher
    ) -> WriteOutcome:
        request = WriteRequest(_CREATE, key, data, correlation_id)

        def place(ctx):
            snapshot, ids, original = _snapshot(ctx, request.command, preview=False)
            outcome = save(ctx, snapshot)
            # Re-read after waiting for the daily order number. Concurrent changes
            # during the save invalidate the entire savepoint, including the lines.
            if get_orderable_items(ctx, ids) != original:
                raise BusinessRejected("CATALOG_CHANGED")
            return outcome

        return run_write(
            self.access,
            self.user,
            self.store_id,
            Permission.ORDER_CREATE,
            request,
            place,
            hasher=hasher,
        )
