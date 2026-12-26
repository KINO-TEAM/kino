"""Read-only synthetic reconciliation of current SIM-12 entries against TOSS-01."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from uuid import UUID

from restaurant.access.public import Permission, StoreContext, require_permission
from restaurant.integrations.public import toss
from restaurant.orders.public import Bill
from restaurant.shared.money import Money


@dataclass(frozen=True)
class Binding:
    """Independent evidence for a transaction and an order-local collection reference."""

    store: UUID
    order: UUID
    reference: UUID
    transaction: str


@dataclass(frozen=True)
class Report:
    results: tuple[toss.Result, ...]
    matched_krw: int

    @property
    def counts(self) -> dict[str, int]:
        return dict(
            Counter(
                r.status if r.status in ("matched", "duplicate") else r.reason for r in self.results
            )
        )


def reconcile(
    ctx: StoreContext,
    orders: tuple[toss.LedgerOrder, ...],
    bills: tuple[Bill, ...],
    notices: tuple[toss.Notice, ...],
    bindings: tuple[Binding, ...],
) -> Report:
    """One complete input batch. No payment execution or mutation of sales totals."""
    require_permission(ctx.role, Permission.ORDER_READ)
    store = ctx.store_id
    indexed = defaultdict(list)
    for bill in bills:
        if bill.store == store:
            indexed[bill.order].append(bill)
    by_payment = defaultdict(list)
    by_collection = Counter()
    for key in bindings:
        if key.store == store:
            by_payment[key.transaction].append(key)
            by_collection[key.order, key.reference] += 1

    def collected(n):
        order = n.pos.order_id
        candidates = by_payment[n.pay.transaction_ref]
        if not candidates:
            return toss.Result("unknown", "missing_key")
        if len(candidates) != 1 or len(indexed[order]) != 1:
            return toss.Result("unknown", "ambiguous_collection")
        key = candidates[0]
        if key.order != order or by_collection[order, key.reference] != 1:
            return toss.Result("unknown", "conflicting_references")
        bill = indexed[order][0]
        if bill.prepaid:
            return toss.Result("excluded", "platform")
        if len(bill.entries) != 1:
            return toss.Result("unknown", "ambiguous_collection")
        entry = bill.entries[0]
        if (
            (entry.store, entry.order, entry.reference) != (store, order, key.reference)
            or type(entry.reference) is not UUID
            or entry.method != "external_card"
            or entry.confirmed is not True
        ):
            return toss.Result("unknown", "unverified_collection")
        if (
            not isinstance(entry.amount, Money)
            or not isinstance(bill.total, Money)
            or not 0 < entry.amount.amount == bill.total.amount == n.pay.total_krw
        ):
            return toss.Result("different", "collection_amount")
        return toss.Result("matched", "same_collection")

    compared = toss.compare_batch(store, orders, notices)
    results = tuple(
        collected(n) if base.status == "matched" else base
        for n, base in zip(notices, compared, strict=True)
    )
    matched = sum(
        n.pay.total_krw for n, r in zip(notices, results, strict=True) if r.status == "matched"
    )
    return Report(results, matched)
