"""Server-only read path for an approved complete, normalized POS and Pay batch."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from restaurant.access.public import Permission, StoreContext
from restaurant.integrations.public import toss
from restaurant.workflows import order_changes, toss_collections
from restaurant.workflows.operating import Operations


@dataclass(frozen=True, slots=True)
class DirectOrder:
    store: UUID
    order: UUID
    revision: int
    source: str

    def __post_init__(self):
        if (
            type(self.store) is not UUID
            or type(self.order) is not UUID
            or type(self.revision) is not int
            or self.revision < 1
            or self.source not in ("phone", "counter")
        ):
            raise ValueError("unverified origin")


@dataclass(frozen=True, slots=True)
class TossBatch:
    notices: tuple[toss.Notice, ...]
    bindings: tuple[toss_collections.Binding, ...]
    origins: tuple[DirectOrder, ...]

    def validate(self, store: UUID):
        if any(type(rows) is not tuple for rows in (self.notices, self.bindings, self.origins)):
            raise PermissionError
        for row in self.notices:
            if (
                type(row) is not toss.Notice
                or row.pos.store_id != store
                or row.pay.store_id != store
            ):
                raise PermissionError
            # Recheck nested fields even when a port bypassed validation via model_copy.
            if toss.Notice.model_validate(row.model_dump()) != row:
                raise PermissionError
        for key in self.bindings:
            if (
                type(key) is not toss_collections.Binding
                or key.store != store
                or type(key.reference) is not UUID
                or type(key.order) is not UUID
                or type(key.transaction) is not str
            ):
                raise PermissionError
        if any(type(ref) is not DirectOrder or ref.store != store for ref in self.origins):
            raise PermissionError


def _ledger(sale, linked, origins):
    revision = sale.order
    source = None
    if len(origins) == 1 and origins[0].revision == revision.version:
        source = origins[0].source
    return toss.LedgerOrder(
        store_id=sale.bill.store,
        id=revision.order,
        channel=linked.channel if linked is not None else "pos" if source else None,
        source=source if linked is None else None,
        platform_prepaid=sale.bill.prepaid,
        items=tuple(
            toss.Item(
                menu_item_id=line.menu_item_id,
                quantity=line.quantity,
                options=tuple(
                    toss.Option(option_id=o.option_id, quantity=o.quantity) for o in line.options
                ),
            )
            for line in revision.snapshot.items
        ),
        total_krw=revision.total.amount,
    )


@dataclass(frozen=True)
class TossReader:
    ops: Operations
    allow: Callable[[StoreContext], bool] | None = None
    read: Callable[[UUID], TossBatch] | None = None

    def compare(self) -> toss_collections.Report:
        if self.allow is None or self.read is None:
            raise PermissionError
        store = self.ops.store
        with self.ops._open(Permission.ORDER_READ) as (ctx, _):
            if self.allow(ctx) is not True:
                raise PermissionError
        try:
            batch = self.read(store)
            if type(batch) is not TossBatch:
                raise PermissionError
            batch.validate(store)
        except Exception:
            raise PermissionError from None

        origins = defaultdict(list)
        for ref in batch.origins:
            origins[ref.order].append(ref)
        orders, bills = [], []
        with self.ops._open(Permission.ORDER_READ) as (ctx, tx):
            if self.allow(ctx) is not True:
                raise PermissionError
            for order in dict.fromkeys(n.pos.order_id for n in batch.notices):
                if order is None:
                    continue
                sale = tx.load(store, "sale", order)
                if sale is None or sale.order.cancelled:
                    continue
                sale.check_scope(store, order)
                order_changes.read_collection(ctx, tx, order)
                linked = tx.load(store, "external-order", order)
                orders.append(_ledger(sale, linked, origins[order]))
                bills.append(sale.bill)
            return toss_collections.reconcile(
                ctx, tuple(orders), tuple(bills), batch.notices, batch.bindings
            )
