"""Read-only reference checks shared by six MVP workflows. Never an execution permit."""

from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import ConfigDict, Field, StringConstraints, model_validator

from kino_contracts.catalog import Positive
from kino_contracts.common import Contract
from kino_contracts.orders import OrderChannel

Token = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:-]{1,96}$")]


class _Value(Contract):
    model_config = ConfigDict(frozen=True, revalidate_instances="always")


class Kitchen(_Value):
    kind: Literal["kitchen"]
    order_id: UUID
    channel: OrderChannel


class Reservation(_Value):
    kind: Literal["reservation"]
    order_id: UUID
    reservation_id: UUID


class Price(_Value):
    kind: Literal["price"]
    channel: OrderChannel
    menu_item_id: UUID
    size_id: Token


class Inventory(_Value):
    kind: Literal["inventory"]
    business_date: date
    recipe_version: Token


class Toss(_Value):
    kind: Literal["toss"]
    order_id: UUID
    transaction_ref: Token


class Load(_Value):
    kind: Literal["load"]
    business_date: date


class Reference(_Value):
    """A version is scoped to the complete target, never a displayed receipt number."""

    store_id: UUID
    target: Kitchen | Reservation | Price | Inventory | Toss | Load = Field(discriminator="kind")
    version: Positive


_SOURCE = {
    "kitchen": "accepted_order",
    "reservation": "reservation",
    "price": "catalog",
    "inventory": "inventory",
    "toss": "direct_order_match",
    "load": "kitchen_board",
}


class Evidence(_Value):
    """Trusted Core adapter output. Observations carry no confirmed reference."""

    source: Literal[
        "accepted_order",
        "reservation",
        "catalog",
        "inventory",
        "direct_order_match",
        "kitchen_board",
        "print_only",
        "reprint",
        "popup_only",
        "unavailable",
    ]
    current: Reference | None = None

    @model_validator(mode="after")
    def check_source(self) -> Self:
        if self.current is None:
            if self.source in _SOURCE.values():
                raise ValueError("Core evidence requires a current reference")
        elif self.source != _SOURCE[self.current.target.kind]:
            raise ValueError("source cannot establish this reference")
        return self


class Matched(_Value):
    status: Literal["matched"] = "matched"
    reason: Literal["same_reference"] = "same_reference"


class Unknown(_Value):
    status: Literal["unknown"] = "unknown"
    reason: Literal["unconfirmed"] = "unconfirmed"


class Rejected(_Value):
    status: Literal["rejected"] = "rejected"
    reason: Literal["wrong_store", "wrong_target", "stale_version"]


def compare_reference(
    requested: Reference, evidence: Evidence, *, authenticated_store: UUID
) -> Matched | Unknown | Rejected:
    """Compare an untrusted selection to a separately loaded Core snapshot, without writes."""
    current = evidence.current
    if requested.store_id != authenticated_store or (
        current is not None and current.store_id != authenticated_store
    ):
        return Rejected(reason="wrong_store")
    if current is None:
        return Unknown()
    if requested.target != current.target:
        return Rejected(reason="wrong_target")
    if requested.version != current.version:
        return Rejected(reason="stale_version")
    return Matched()
