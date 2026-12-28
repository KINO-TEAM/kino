"""Model registry for the component-only OpenAPI document (ADR-013)."""

from pydantic.json_schema import models_json_schema

from . import bridge, catalog_changes, closing, desk, orders, wire
from . import catalog as menu
from .common import Money, Page, PageQuery, Problem

REQUESTS = (
    desk.ReservationRequest,
    bridge.BridgeRegistration,
    bridge.BridgeCopy,
    bridge.BridgeResult,
    wire.WireFrame,
    closing.ClosingRequest,
    PageQuery,
    menu.MenuGroupCreate,
    menu.MenuItemListQuery,
    menu.MenuItemCreate,
    menu.OptionGroupCreate,
    menu.MenuGroupPatch,
    menu.MenuItemPatch,
    menu.OptionSaleStatusPatch,
    catalog_changes.PizzaPriceQuoteRequest,
    catalog_changes.MenuChangeQuoteRequest,
    catalog_changes.CatalogChangeRequest,
    orders.OrderCreateRequest,
    orders.OrderListQuery,
    orders.OrderEditQuoteRequest,
    orders.OrderPatch,
)
RESPONSES = (
    desk.DeskReservation,
    desk.DeskHistory,
    desk.OrderEvidence,
    desk.OrderTrail,
    desk.DeskQueue,
    desk.DeskReminders,
    bridge.BridgeQueueItem,
    bridge.BridgeAttempt,
    closing.ClosingResult,
    Money,
    Problem,
    Page[menu.MenuGroup],
    Page[menu.MenuItem],
    Page[menu.OptionGroup],
    menu.MenuItemDetail,
    catalog_changes.CatalogPlan,
    catalog_changes.CatalogChangeResult,
    orders.OrderCreated,
    orders.OrderQuote,
    orders.Order,
    orders.OrderPage,
    orders.OrderEditQuote,
    orders.OrderUpdated,
)

# Draft sections 3-2 through 3-4. These annotations do not change field validation.
PROPOSALS = (
    "ClosingRequest",
    "ClosingResult",
    "MenuGroupPatch",
    "MenuItemPatch",
    "OptionSaleStatusPatch",
    "OrderQuote",
    "OrderQuoteItem",
    "OrderDaySummary",
    "OrderItemLine",
    "ChannelStats",
    "HourStats",
    "FulfillmentStats",
    "ContactInput",
    "OrderContact",
    "MaskedContact",
)
HEADER_EXTRAS = (
    "fulfillment_type",
    "table_label",
    "customer_id",
    "payment_method",
    "payment_status",
)
CONTACT_EXTRAS = ("contact", "store_request", "rider_request", "utensils_needed", "adjustments")
PROPOSED_FIELDS = {
    "OrderCreateRequest": (*HEADER_EXTRAS, *CONTACT_EXTRAS),
    "Order": (*HEADER_EXTRAS, *CONTACT_EXTRAS, "paid_at", "items_total"),
    "OrderListQuery": ("fulfillment_type", "payment_status", "customer_id"),
    "OrderSummary": (*HEADER_EXTRAS, "contact_masked", "has_note", "item_lines"),
    "OrderPage": ("business_date", "summary"),
}


def _proposal(node: dict) -> None:
    node["x-kino-proposal"] = True
    existing = node.get("description", "")
    node["description"] = ("POS 연습용 제안. " + existing).strip()


def openapi_document() -> dict:
    _, schema = models_json_schema(
        [(model, "validation") for model in REQUESTS]
        + [(model, "serialization") for model in RESPONSES],
        ref_template="#/components/schemas/{model}",
    )
    components = schema["$defs"]
    for name in PROPOSALS:
        _proposal(components[name])
    for model, fields in PROPOSED_FIELDS.items():
        for field in fields:
            _proposal(components[model]["properties"][field])
    return {
        "openapi": "3.1.0",
        "info": {"title": "KINO HTTP contracts", "version": "1.0.0"},
        "paths": {},
        "components": {"schemas": components},
    }
