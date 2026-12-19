"""POS order contracts. The quote and POS extension fields follow draft sections 3-2/3-3."""

import re
from datetime import date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    MISSING,
    AfterValidator,
    AwareDatetime,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

from kino_contracts.catalog import NonNegative, Positive, PriceRule, SelectedOptions
from kino_contracts.common import Contract, Money, Page, PageQuery

OrderChannel = Literal["pos", "baemin", "coupang_eats", "yogiyo", "ddangyo"]
OrderStatus = Literal["accepted"]
FulfillmentType = Literal["delivery", "takeout", "dine_in"]
PaymentMethod = Literal["card", "cash", "transfer", "platform_prepaid", "other"]
PaymentStatus = Literal["paid", "unpaid"]
AdjustmentKind = Literal["discount", "delivery_fee", "packaging_fee", "other_fee"]
Quantity = Annotated[int, Field(strict=True, ge=1, le=99)]
TableLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10)]
Memo = Annotated[str, Field(max_length=200)]
RequestText = Annotated[str, Field(max_length=500)]
Label = Annotated[str, StringConstraints(min_length=1, max_length=40)]


def _calendar_date(value: object) -> object:
    if type(value) is date or (
        isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
    ):
        return value
    raise ValueError("expected YYYY-MM-DD")


def _timestamp(value: object) -> object:
    if isinstance(value, datetime) or (isinstance(value, str) and "T" in value):
        return value
    raise ValueError("expected an ISO-8601 timestamp with time zone")


BusinessDate = Annotated[date, BeforeValidator(_calendar_date)]
Timestamp = Annotated[AwareDatetime, BeforeValidator(_timestamp)]


class OrderItemInput(Contract):
    menu_item_id: UUID
    quantity: Quantity
    options: SelectedOptions = Field(default_factory=list)


class AdjustmentInput(Contract):
    kind: AdjustmentKind
    name: Label
    amount: NonNegative


class ContactInput(Contract):
    customer_name: str | None | MISSING = MISSING
    phone: str | None | MISSING = MISSING
    address: str | None | MISSING = MISSING
    address_detail: str | None | MISSING = MISSING

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        if value is not None and (
            not re.fullmatch(r"[0-9 -]+", value) or not 8 <= len(re.findall("[0-9]", value)) <= 12
        ):
            raise ValueError("expected 8 to 12 phone digits")
        return value


class OrderCreateRequest(Contract):
    """Also used by quote. Prices, channel and actor are server-owned."""

    items: Annotated[list[OrderItemInput], Field(min_length=1)]
    memo: Memo | MISSING = MISSING
    fulfillment_type: FulfillmentType = "takeout"
    table_label: TableLabel | MISSING = MISSING
    customer_id: UUID | MISSING = MISSING
    contact: ContactInput | MISSING = MISSING
    store_request: RequestText | MISSING = MISSING
    rider_request: RequestText | MISSING = MISSING
    utensils_needed: StrictBool = False
    adjustments: list[AdjustmentInput] = Field(default_factory=list)
    payment_method: PaymentMethod | MISSING = MISSING
    payment_status: PaymentStatus = "unpaid"

    @model_validator(mode="after")
    def check_fulfillment(self) -> Self:
        if self.table_label is not MISSING and self.fulfillment_type != "dine_in":
            raise ValueError("table_label requires dine_in")
        if self.rider_request is not MISSING and self.fulfillment_type != "delivery":
            raise ValueError("rider_request requires delivery")
        # Existing customer references require a store-scoped lookup before accepting delivery.
        if self.fulfillment_type == "delivery":
            contact = self.contact
            for field in ("phone", "address"):
                value = getattr(contact, field, MISSING)
                if value is MISSING and self.customer_id is not MISSING:
                    continue
                if not isinstance(value, str) or not value.strip():
                    raise ValueError("delivery requires phone and address")
        return self


class OrderCreated(Contract):
    """Exact allowlist for creation and replay. Never inherit from a read model."""

    id: UUID
    order_no: Positive
    status: OrderStatus
    channel: Literal["pos"]
    total: Money
    ordered_at: Timestamp
    business_date: BusinessDate
    version: Positive


class SelectedOption(Contract):
    option_group_id: UUID | None
    option_group_name: str
    price_rule: PriceRule
    option_id: UUID | None
    name: str
    price_delta: Money
    quantity: Positive


class _PricedLine(Contract):
    name: str
    selected_options: list[SelectedOption]
    unit_price: Money
    quantity: Quantity
    line_total: Money


class OrderQuoteItem(_PricedLine):
    menu_item_id: UUID

    @model_validator(mode="after")
    def check_pos_links(self) -> Self:
        _require_pos_options(self.selected_options)
        return self


class OrderItem(_PricedLine):
    id: UUID
    menu_item_id: UUID | None


class Adjustment(Contract):
    kind: AdjustmentKind
    name: str
    amount: Money


class _Totals(Contract):
    items_total: Money
    adjustments: list[Adjustment]
    total: Money


class OrderQuote(_Totals):
    items: Annotated[list[OrderQuoteItem], Field(min_length=1)]


class OrderContact(Contract):
    customer_name: str | None
    phone: str | None
    address: str | None
    address_detail: str | None


class CreatedBy(Contract):
    actor_type: Literal["user", "ai", "system"]
    actor_id: UUID


class _OrderHeader(Contract):
    id: UUID
    order_no: Positive
    status: OrderStatus
    channel: OrderChannel
    fulfillment_type: FulfillmentType
    table_label: TableLabel | None
    customer_id: UUID | None
    payment_method: PaymentMethod | None
    payment_status: PaymentStatus
    ordered_at: Timestamp
    business_date: BusinessDate


def _require_pos_options(options: list[SelectedOption]) -> None:
    if any(o.option_id is None or o.option_group_id is None for o in options):
        raise ValueError("POS options require catalog references")


class Order(_OrderHeader, _Totals):
    contact: OrderContact | None
    store_request: RequestText | None
    rider_request: RequestText | None
    utensils_needed: StrictBool
    items: Annotated[list[OrderItem], Field(min_length=1)]
    paid_at: Timestamp | None
    memo: Memo | None
    created_by: CreatedBy
    version: Positive

    @model_validator(mode="after")
    def check_pos_links(self) -> Self:
        if self.channel == "pos":
            for item in self.items:
                if item.menu_item_id is None:
                    raise ValueError("POS lines require a menu item")
                _require_pos_options(item.selected_options)
        return self


class OrderListQuery(PageQuery):
    business_date: BusinessDate | None = None
    status: OrderStatus | None = None
    fulfillment_type: FulfillmentType | None = None
    payment_status: PaymentStatus | None = None
    customer_id: UUID | None = None


class MaskedContact(Contract):
    customer_name: str | None
    phone_last4: Annotated[str, Field(pattern=r"^[0-9]{4}$")] | None
    address_short: str | None


class OrderItemLine(Contract):
    name: str
    quantity: Quantity
    option_names: list[str]


class OrderSummary(_OrderHeader):
    contact_masked: MaskedContact | None
    has_note: StrictBool
    total: Money
    item_count: Positive
    item_lines: Annotated[list[OrderItemLine], Field(min_length=1)]


class OrderStats(Contract):
    order_count: NonNegative
    total: Money


class ChannelStats(OrderStats):
    channel: OrderChannel


class HourStats(OrderStats):
    hour: Annotated[int, Field(strict=True, ge=0, le=23)]


class FulfillmentStats(OrderStats):
    fulfillment_type: FulfillmentType


class OrderDaySummary(OrderStats):
    by_channel: list[ChannelStats]
    by_hour: list[HourStats]
    by_fulfillment: list[FulfillmentStats]
    unpaid: OrderStats


class OrderPage(Page[OrderSummary]):
    business_date: BusinessDate
    summary: OrderDaySummary


class OrderEditItem(OrderItemInput):
    order_item_id: UUID | MISSING = MISSING


def _unique_sources(items: list[OrderEditItem]) -> list[OrderEditItem]:
    sources = [item.order_item_id for item in items if item.order_item_id is not MISSING]
    if len(sources) != len(set(sources)):
        raise ValueError("an original order line can only be used once")
    return items


EditItems = Annotated[list[OrderEditItem], Field(min_length=1), AfterValidator(_unique_sources)]


class OrderEditQuoteRequest(Contract):
    items: EditItems


class OrderEditQuoteLine(Contract):
    # An increase can span two different unit prices.
    name: str
    selected_options: list[SelectedOption]
    line_total: Money


class OrderEditQuote(Contract):
    items: Annotated[list[OrderEditQuoteLine], Field(min_length=1)]
    total: Money


class OrderPatch(Contract):
    model_config = ConfigDict(
        json_schema_extra={
            "minProperties": 1,
            "dependentRequired": {"items": ["expected_total"], "expected_total": ["items"]},
        }
    )
    items: EditItems | MISSING = MISSING
    expected_total: NonNegative | MISSING = MISSING
    memo: Memo | MISSING = MISSING
    store_request: RequestText | MISSING = MISSING
    rider_request: RequestText | MISSING = MISSING
    utensils_needed: StrictBool | MISSING = MISSING

    @model_validator(mode="after")
    def require_changes(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("supply at least one change")
        if (self.items is MISSING) != (self.expected_total is MISSING):
            raise ValueError("items and expected_total must be supplied together")
        return self


class OrderUpdated(Contract):
    id: UUID
    version: Positive
