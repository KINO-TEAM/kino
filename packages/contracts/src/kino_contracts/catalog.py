"""Catalog v1 payloads, including proposed POS edits. No persistence or pricing logic."""

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    MISSING,
    AfterValidator,
    AwareDatetime,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from kino_contracts.common import Contract, Money, PageQuery

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
Description = Annotated[str, StringConstraints(max_length=200)]
SaleStatus = Literal["on_sale", "sold_out"]
PriceRule = Literal["sum", "max"]
NonNegative = Annotated[int, Field(strict=True, ge=0)]
Positive = Annotated[int, Field(strict=True, ge=1)]
# Temporary upper bound from the v1 draft, pending D03.
OptionQuantity = Annotated[int, Field(strict=True, ge=1, le=10)]


def _unique_ids(ids: list[UUID]) -> list[UUID]:
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate ID")
    return ids


OptionGroupIds = Annotated[
    list[UUID], AfterValidator(_unique_ids), Field(json_schema_extra={"uniqueItems": True})
]


class _CatalogRecord(Contract):
    id: UUID
    name: Name
    sort_order: NonNegative
    version: Positive
    created_at: AwareDatetime
    updated_at: AwareDatetime

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def require_iso_timestamp(cls, value: object) -> object:
        # AwareDatetime also accepts Unix timestamps, which the POS doesn't consume.
        if isinstance(value, datetime) or (isinstance(value, str) and "T" in value):
            return value
        raise ValueError("expected an ISO-8601 timestamp with time zone")


class MenuGroupCreate(Contract):
    name: Name
    description: Description | None = None


class MenuGroup(_CatalogRecord):
    description: Description | None


class OptionCreate(Contract):
    name: Name
    price_delta: Money
    sale_status: SaleStatus = "on_sale"
    max_quantity: OptionQuantity = 1


class Option(Contract):
    id: UUID
    name: Name
    price_delta: Money
    sale_status: SaleStatus
    max_quantity: OptionQuantity
    sort_order: NonNegative


class _OptionGroup[T: (OptionCreate, Option)](Contract):
    min_select: NonNegative
    max_select: Positive
    options: Annotated[list[T], Field(min_length=1)]

    @model_validator(mode="after")
    def validate_selection_range(self) -> Self:
        # Temporary sell-outs don't change the group's configured capacity.
        if not self.min_select <= self.max_select <= sum(o.max_quantity for o in self.options):
            raise ValueError("expected min_select <= max_select <= total option capacity")
        return self


class OptionGroupCreate(_OptionGroup[OptionCreate]):
    name: Name
    price_rule: PriceRule = "sum"
    sort_order: NonNegative | MISSING = MISSING


class OptionGroup(_OptionGroup[Option], _CatalogRecord):
    price_rule: PriceRule

    @field_validator("options")
    @classmethod
    def validate_options(cls, options: list[Option]) -> list[Option]:
        _unique_ids([option.id for option in options])
        if options != sorted(options, key=lambda o: o.sort_order):
            raise ValueError("expected options in sort_order")
        return options


class MenuItemListQuery(PageQuery):
    sale_status: SaleStatus | None = None


class MenuItemCreate(Contract):
    name: Name
    price: Money
    sale_status: SaleStatus = "on_sale"
    sort_order: NonNegative | MISSING = MISSING
    menu_group_id: UUID | None = None
    option_group_ids: OptionGroupIds = Field(default_factory=list)


class MenuItem(_CatalogRecord):
    price: Money
    sale_status: SaleStatus
    menu_group_id: UUID | None
    option_group_ids: OptionGroupIds


class MenuItemDetail(MenuItem):
    option_groups: list[OptionGroup]

    @model_validator(mode="after")
    def validate_expansion(self) -> Self:
        if [group.id for group in self.option_groups] != self.option_group_ids:
            raise ValueError("expected option_groups in option_group_ids order")
        _unique_ids([option.id for group in self.option_groups for option in group.options])
        return self


class SelectedOptionInput(Contract):
    option_id: UUID
    quantity: OptionQuantity = 1


def _unique_selections(options: list[SelectedOptionInput]) -> list[SelectedOptionInput]:
    _unique_ids([option.option_id for option in options])
    return options


SelectedOptions = Annotated[list[SelectedOptionInput], AfterValidator(_unique_selections)]


# Proposed operations in section 3-4. Missing keys leave the corresponding values intact.
class _Patch(Contract):
    model_config = ConfigDict(json_schema_extra={"minProperties": 1})

    @model_validator(mode="after")
    def require_change(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("provide at least one field to change")
        return self


class MenuGroupPatch(_Patch):
    name: Name | MISSING = MISSING
    sort_order: NonNegative | MISSING = MISSING


class MenuItemPatch(_Patch):
    name: Name | MISSING = MISSING
    price: Money | MISSING = MISSING
    sale_status: SaleStatus | MISSING = MISSING
    menu_group_id: UUID | None | MISSING = MISSING


class OptionSaleStatusPatch(Contract):
    sale_status: SaleStatus
