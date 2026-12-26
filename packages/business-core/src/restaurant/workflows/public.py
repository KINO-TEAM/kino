"""Coordinate catalog and orders within the same store transaction (ADR-015)."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from hmac import compare_digest
from typing import Protocol
from uuid import UUID

from restaurant.access.public import (
    AuthenticatedUser,
    Permission,
    StoreAccess,
    StoreContext,
    require_permission,
    run_write,
)
from restaurant.catalog.public import get_orderable_items
from restaurant.orders.public import accepted_detail, calculate, quote, save
from restaurant.shared.clock import Clock, utc_now
from restaurant.shared.db.writes import WriteScope, inspect_key
from restaurant.shared.idempotency import (
    BusinessRejected,
    InputHasher,
    KeyReused,
    Receipt,
    ResultUnavailable,
    WriteContract,
    WriteOutcome,
    WriteRequest,
    validate_key,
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


def _check_fields(data, *, preview):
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


def _snapshot(ctx, data, *, preview):
    _check_fields(data, preview=preview)
    items = data["items"]
    ids = list(dict.fromkeys(UUID(item["menu_item_id"]) for item in items))
    catalog = get_orderable_items(ctx, ids)
    return calculate(ctx, items, catalog), ids, catalog


@dataclass(frozen=True)
class AcceptedOrder:
    """Synthetic committed outcome. The reader supplies the expiration boundary."""

    store_id: UUID
    actor: UUID
    operation: str
    key: str = field(repr=False)
    hash_version: int
    digest: bytes = field(repr=False)
    order_id: UUID
    expires_at: datetime


class AcceptanceReader(Protocol):
    def find(self, ctx: StoreContext, operation: str, key: str) -> AcceptedOrder | None: ...


@dataclass(frozen=True)
class OrderService:
    access: StoreAccess
    user: AuthenticatedUser
    store_id: UUID

    @contextmanager
    def _acceptance_context(self, key: str) -> Iterator[StoreContext]:
        validate_key(key)
        with self.access.open(self.user, self.store_id, Permission.ORDER_READ) as ctx:
            require_permission(ctx.role, Permission.ORDER_READ)
            if ctx.store_id != self.store_id or ctx.user.id != self.user.id:
                raise ResultUnavailable
            yield ctx

    def recover(
        self,
        data: dict,
        *,
        key: str,
        correlation_id: UUID,
        hasher: InputHasher,
        clock: Clock = utc_now,
    ) -> dict:
        """Read a committed POS acceptance under the original key lock, without a write handler."""
        with self._acceptance_context(key) as ctx:
            scope = WriteScope(ctx.store_id, ctx.user.id)
            request = WriteRequest(_CREATE, key, data, correlation_id)
            try:
                outcome = inspect_key(ctx.session, scope, request, hasher, clock)
                # Missing and retryable bindings are never permission to place an order.
                if (
                    not isinstance(outcome, Receipt)
                    or not outcome.replayed
                    or outcome.status != 201
                    or outcome.version != 1
                ):
                    raise ResultUnavailable
                _check_fields(data, preview=False)
            except (ValueError, BusinessRejected):
                # Missing historical hash keys and unsupported inputs are not recoverable.
                raise ResultUnavailable from None
            return accepted_detail(ctx, outcome.body, data["items"])

    def recover_accepted(
        self, data: dict, *, key: str, hasher: InputHasher, reader: AcceptanceReader, now: datetime
    ) -> UUID:
        """SIM-07 UUID-only contract for synthetic readers."""
        with self._acceptance_context(key) as ctx:
            row = reader.find(ctx, _CREATE.operation, key)
            if (
                row is None
                or row.store_id != ctx.store_id
                or row.actor != ctx.user.id
                or row.operation != _CREATE.operation
                or row.key != key
                or not isinstance(row.order_id, UUID)
                or now.utcoffset() is None
                or row.expires_at.utcoffset() is None
                or now >= row.expires_at
            ):
                raise ResultUnavailable
            if not compare_digest(row.digest, hasher.digest(data, version=row.hash_version)):
                raise KeyReused
            return row.order_id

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
