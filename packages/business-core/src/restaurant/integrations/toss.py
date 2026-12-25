"""Read-only, synthetic reconciliation. No payment state or sales writes."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

type Key = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,96}$", strict=True)]
type Quantity = Annotated[int, Field(ge=1, le=999, strict=True)]
type Amount = Annotated[int, Field(ge=0, le=2147483647, strict=True)]


class _Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class Option(_Snapshot):
    option_id: UUID
    quantity: Quantity


class Item(_Snapshot):
    menu_item_id: UUID
    quantity: Quantity
    options: tuple[Option, ...]


class Basket(_Snapshot):
    store_id: UUID
    items: tuple[Item, ...] = Field(min_length=1)
    total_krw: Amount


class LedgerOrder(Basket):
    id: UUID
    channel: Key | None
    source: Key | None
    platform_prepaid: bool | None = Field(strict=True)


class PosSlip(Basket):
    order_id: UUID | None
    pos_ref: Key | None


class PaymentRef(_Snapshot):
    store_id: UUID
    pos_ref: Key | None
    transaction_ref: Key | None
    total_krw: Amount


class Notice(_Snapshot):
    pos: PosSlip
    pay: PaymentRef


@dataclass(frozen=True)
class Result:
    status: Literal["matched", "different", "unknown", "excluded", "duplicate"]
    reason: str


def _lines(basket: Basket):
    # Ignore print order, but never flatten options across distinct menu lines.
    lines = Counter()
    for item in basket.items:
        options = tuple(sorted((o.option_id, o.quantity) for o in item.options))
        lines[item.menu_item_id, options] += item.quantity
    return lines


def compare_batch(
    authenticated_store: UUID, orders: tuple[LedgerOrder, ...], notices: tuple[Notice, ...]
) -> tuple[Result, ...]:
    """Compare one complete synthetic batch in input order. No durable deduplication."""
    ledger = defaultdict(list)
    for order in orders:
        if order.store_id == authenticated_store:
            ledger[order.id].append(order)
    # Preflight every key so conflicting evidence cannot win by arriving first.
    links = defaultdict(set)

    def keys(n):
        return (
            ("transaction", n.pay.transaction_ref),
            ("pos", n.pos.pos_ref),
            ("pos", n.pay.pos_ref),
            ("order", n.pos.order_id),
        )

    def signature(n):
        return (
            n.pos.store_id,
            n.pos.order_id,
            n.pos.pos_ref,
            n.pos.total_krw,
            frozenset(_lines(n.pos).items()),
            n.pay,
        )

    for n in notices:
        if n.pos.store_id == n.pay.store_id == authenticated_store:
            identity = signature(n)
            for key in keys(n):
                if key[1] is not None:
                    links[key].add(identity)

    seen = set()

    def compare(n: Notice) -> Result:
        pos, pay = n.pos, n.pay
        if not authenticated_store == pos.store_id == pay.store_id:
            return Result("excluded", "wrong_store")
        if pos.order_id is None:
            return Result("unknown", "missing_key")
        conflict = any(len(links[key]) > 1 for key in keys(n) if key[1] is not None)
        candidates = ledger.get(pos.order_id, [])
        if len(candidates) != 1:
            return Result("unknown", "conflicting_references" if conflict else "order_not_unique")
        order = candidates[0]
        if order.platform_prepaid or order.channel in {
            "baemin",
            "coupang_eats",
            "yogiyo",
            "ddangyo",
        }:
            return Result("excluded", "platform")
        if (
            order.channel != "pos"
            or order.source not in {"phone", "counter"}
            or order.platform_prepaid is None
        ):
            return Result("unknown", "unverified_source")
        identity = signature(n)
        if identity in seen:
            return Result("duplicate", "repeated_notice")
        seen.add(identity)
        if conflict:
            return Result("unknown", "conflicting_references")
        if not pos.pos_ref or not pay.pos_ref or not pay.transaction_ref:
            return Result("unknown", "missing_key")
        if pos.pos_ref != pay.pos_ref:
            return Result("different", "pos_reference")
        if _lines(order) != _lines(pos):
            return Result("different", "items")
        if not order.total_krw == pos.total_krw == pay.total_krw:
            return Result("different", "amount")
        return Result("matched", "same_items_and_reference")

    return tuple(compare(n) for n in notices)
