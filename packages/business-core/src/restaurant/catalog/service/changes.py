"""KINO menu changes. All policy lookups must be server-local and side-effect free."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from hmac import compare_digest
from uuid import UUID

from restaurant.catalog.domain.menu_item import SaleStatus
from restaurant.catalog.service.offers import Offer
from restaurant.shared.clock import to_utc
from restaurant.shared.idempotency import BusinessRejected, InputHasher, canonical
from restaurant.shared.money import Money

CHANGE_OPERATION = "catalog.change.apply"


@dataclass(frozen=True)
class CatalogVariant:
    """One configured menu row per channel and size. Never infer kind from display names."""

    store_id: UUID
    item_id: UUID
    kind: str
    channel: str
    size: str


@dataclass(frozen=True)
class PriceApproval:
    """Verified owner PIN evidence for a specific catalog plan, never the PIN itself."""

    id: UUID
    store_id: UUID
    actor_id: UUID
    plan_hash: bytes
    expires_at: datetime

    @staticmethod
    def digest(plan: dict, hasher: InputHasher) -> bytes:
        return hasher.digest({"operation": CHANGE_OPERATION, "plan": plan})


type ResolveVariant = Callable[[UUID, UUID], CatalogVariant | None]


@dataclass(frozen=True)
class CatalogPolicy:
    is_manager: Callable[[UUID, UUID], bool]
    variant: ResolveVariant
    owner_approval: Callable[[UUID, UUID, UUID], PriceApproval | None]

    def __post_init__(self):
        if not all(callable(f) for f in (self.is_manager, self.variant, self.owner_approval)):
            raise ValueError("catalog policy requires trusted server verifiers")


def require_approval(
    proof: PriceApproval | None,
    approval_id: UUID,
    store: UUID,
    actor: UUID,
    plan: dict,
    hasher: InputHasher,
    now: datetime,
) -> None:
    if (
        not isinstance(proof, PriceApproval)
        or (proof.id, proof.store_id, proof.actor_id) != (approval_id, store, actor)
        or not isinstance(proof.plan_hash, bytes)
        or not isinstance(proof.expires_at, datetime)
        or proof.expires_at.utcoffset() is None
        or to_utc(proof.expires_at) <= now
        or not compare_digest(proof.plan_hash, PriceApproval.digest(plan, hasher))
    ):
        raise BusinessRejected("APPROVAL_REQUIRED")


def _line(
    store: UUID, row: Offer, price: Money, status: str, resolve: ResolveVariant, *, pizza: bool
) -> dict:
    if row.store != store:
        raise BusinessRejected("INVALID_TARGET")
    if price.amount > 2**63 - 1 or row.version >= 2**31 - 1:
        raise BusinessRejected("VALIDATION_FAILED")
    if price == row.price and status == row.status:
        raise BusinessRejected("VALIDATION_FAILED")
    channel = size = None
    if price != row.price:
        variant = resolve(store, row.item)
        if (
            not isinstance(variant, CatalogVariant)
            or (variant.store_id, variant.item_id) != (store, row.item)
            or (pizza and variant.kind != "pizza")
            or not isinstance(variant.channel, str)
            or not isinstance(variant.size, str)
            or not variant.channel.strip()
            or not variant.size.strip()
        ):
            raise BusinessRejected("INVALID_TARGET")
        channel, size = variant.channel, variant.size
    return dict(
        menu_item_id=str(row.item),
        version=row.version,
        price=row.price.to_contract(),
        sale_status=row.status,
        new_price=price.to_contract(),
        new_sale_status=status,
        channel=channel,
        size=size,
    )


def item_quote(
    store: UUID,
    row: Offer,
    price: Money | None,
    status: str | None,
    resolve: ResolveVariant,
) -> dict:
    if status is not None and status not in (SaleStatus.SOLD_OUT, SaleStatus.ON_SALE):
        raise BusinessRejected("VALIDATION_FAILED")
    line = _line(
        store,
        row,
        price if price is not None else row.price,
        status if status is not None else row.status,
        resolve,
        pizza=False,
    )
    return dict(store_id=str(store), increase=None, items=[line])


def pizza_quote(
    store: UUID, rows: Sequence[Offer], increase: Money, resolve: ResolveVariant
) -> dict:
    if not rows or len({r.item for r in rows}) != len(rows) or increase.amount <= 0:
        raise BusinessRejected("INVALID_TARGET")
    return dict(
        store_id=str(store),
        increase=increase.to_contract(),
        items=[_line(store, r, r.price + increase, r.status, resolve, pizza=True) for r in rows],
    )


def check_plan(store: UUID, rows: Sequence[Offer], plan: dict, resolve: ResolveVariant) -> bool:
    """Rebuild every field from current rows and server mappings. Return whether PIN is required."""
    if plan["store_id"] != str(store) or not rows or len(rows) != len(plan["items"]):
        raise BusinessRejected("INVALID_TARGET")
    for row, item in zip(rows, plan["items"], strict=True):
        if (row.store, str(row.item)) != (store, item["menu_item_id"]):
            raise BusinessRejected("INVALID_TARGET")
        if (row.version, row.price.to_contract(), row.status) != (
            item["version"],
            item["price"],
            item["sale_status"],
        ):
            raise BusinessRejected("VERSION_CONFLICT")
    if plan["increase"] is not None:
        expected = pizza_quote(store, rows, Money.from_contract(plan["increase"]), resolve)
        price_change = True
    else:
        if len(rows) != 1:
            raise BusinessRejected("INVALID_TARGET")
        target = plan["items"][0]
        price = Money.from_contract(target["new_price"])
        expected = item_quote(store, rows[0], price, target["new_sale_status"], resolve)
        price_change = price != rows[0].price
    if canonical(expected) != canonical(plan):
        raise BusinessRejected("PLAN_MISMATCH")
    return price_change
