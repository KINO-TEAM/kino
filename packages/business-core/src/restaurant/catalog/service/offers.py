"""SIM-09 synthetic menu changes. No production persistence or transport."""

from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from restaurant.access.public import (
    Permission,
    PermissionDeniedError,
    StoreContext,
    require_permission,
)
from restaurant.catalog.domain.menu_item import SaleStatus
from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key
from restaurant.shared.money import Money


@dataclass(frozen=True)
class Offer:
    store: UUID
    item: UUID
    version: int
    price: Money
    status: str

    def __post_init__(self):
        if (
            not isinstance(self.store, UUID)
            or not isinstance(self.item, UUID)
            or type(self.version) is not int
            or self.version < 1
            or not isinstance(self.price, Money)
            or self.price.amount > 2**63 - 1
        ):
            raise ValueError("invalid menu offer")
        SaleStatus(self.status)


@dataclass(frozen=True)
class ChangeOffer(Offer):
    """Version denotes the expected prior revision."""


Scope = tuple[UUID, UUID, str, str]


class OfferTransaction(Protocol):
    def receipt(self, scope: Scope) -> tuple[ChangeOffer, Offer | None] | None: ...
    def remember(self, scope: Scope, command: ChangeOffer) -> None: ...
    def load(self, store: UUID, item: UUID) -> Offer: ...
    def approved_price(self, actor: UUID, current: Offer, command: ChangeOffer) -> bool:
        """Verify owner approval for this exact price transition under the item lock."""
        ...

    def commit(self, scope: Scope, command: ChangeOffer, result: Offer) -> None:
        """Persist offer, receipt and audit together."""
        ...


class OfferRepository(Protocol):
    def transaction(self) -> AbstractContextManager[OfferTransaction]:
        """Serialize same-key and same-item changes."""
        ...


def change_offer(
    ctx: StoreContext, repository: OfferRepository, command: ChangeOffer, *, key: str
) -> Offer:
    require_permission(ctx.role, Permission.MENU_WRITE)
    if command.store != ctx.store_id:
        raise PermissionDeniedError
    validate_key(key)
    scope = (ctx.store_id, ctx.user.id, "sim.offer.change", key)
    with repository.transaction() as tx:
        prior = tx.receipt(scope)
        if prior is not None:
            original, result = prior
            if original != command:
                raise KeyReused
            if result is not None and result != Offer(
                ctx.store_id, command.item, command.version + 1, command.price, command.status
            ):
                raise BusinessRejected("INVALID_RECEIPT")
            if result is not None:
                return result
        current = tx.load(ctx.store_id, command.item)
        if (current.store, current.item) != (ctx.store_id, command.item):
            raise PermissionDeniedError
        approval = getattr(tx, "approved_price", None)
        if current.version != command.version:
            failure = "VERSION_CONFLICT"
            tx.remember(scope, command)
        elif current.price != command.price and (
            not callable(approval) or approval(ctx.user.id, current, command) is not True
        ):
            failure = "APPROVAL"
            tx.remember(scope, command)
        else:
            result = Offer(
                ctx.store_id, command.item, current.version + 1, command.price, command.status
            )
            tx.commit(scope, command, result)
            return result
    # Leave the transaction normally so the input binding survives rejection.
    raise BusinessRejected(failure)
