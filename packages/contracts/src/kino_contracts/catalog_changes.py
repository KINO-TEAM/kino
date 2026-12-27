"""Opt-in CAT-03/PRICE-01 commands. The server checks every quoted field again."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator

from kino_contracts.catalog import Positive, SaleStatus
from kino_contracts.common import Contract, Money


class MenuChangeQuoteRequest(Contract):
    new_price: Money | None = None
    new_sale_status: SaleStatus | None = None


class PizzaPriceQuoteRequest(Contract):
    menu_item_ids: Annotated[list[UUID], Field(min_length=1)]
    increase: Money

    @field_validator("menu_item_ids")
    @classmethod
    def unique_items(cls, ids: list[UUID]) -> list[UUID]:
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate menu item")
        return ids


class CatalogChangeLine(Contract):
    menu_item_id: UUID
    version: Positive
    price: Money
    sale_status: SaleStatus
    new_price: Money
    new_sale_status: SaleStatus
    channel: str | None
    size: str | None


class CatalogPlan(Contract):
    store_id: UUID
    increase: Money | None
    items: Annotated[list[CatalogChangeLine], Field(min_length=1)]


class CatalogChangeRequest(Contract):
    plan: CatalogPlan
    approval_id: UUID | None = None


class AppliedCatalogLine(CatalogChangeLine):
    new_version: Positive
    kino_status: Literal["applied"]
    external_status: Literal["unconfirmed"]


class CatalogChangeResult(Contract):
    store_id: UUID
    items: Annotated[list[AppliedCatalogLine], Field(min_length=1)]
