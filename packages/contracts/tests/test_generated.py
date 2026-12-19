"""Generation must keep the wire types and the POS preview boundary visible."""

from kino_contracts.schema import openapi_document


def test_wire_registry_and_refs():
    doc = openapi_document()
    schemas = doc["components"]["schemas"]
    assert not doc["paths"]
    assert {
        "MenuGroup",
        "OptionGroup",
        "MenuItem",
        "MenuItemCreate",
        "MenuItemDetail",
        "OrderPatch",
        "OrderEditQuoteRequest",
        "OrderEditQuote",
        "OrderUpdated",
        "OrderCreateRequest",
        "OrderCreated",
        "OrderQuote",
        "Order",
        "OrderListQuery",
        "OrderPage",
        "SelectedOptionInput",
        "Money",
        "Problem",
    } <= schemas.keys()
    assert set(schemas["OrderCreated"]["properties"]) == {
        "id",
        "order_no",
        "channel",
        "status",
        "total",
        "ordered_at",
        "business_date",
        "version",
    }
    assert schemas["OrderCreateRequest"]["required"] == ["items"]
    assert schemas["OrderItemInput"]["required"] == ["menu_item_id", "quantity"]
    assert schemas["MenuItemCreate"]["properties"]["price"]["$ref"] == "#/components/schemas/Money"

    def resolve(node):
        if isinstance(node, dict):
            if "$ref" in node:
                assert node["$ref"].startswith("#/components/schemas/")
                assert node["$ref"].split("/")[-1] in schemas
            for value in node.values():
                resolve(value)
        if isinstance(node, list):
            for child in node:
                resolve(child)

    resolve(doc)


def test_proposals_mark_fields_without_promising_endpoints():
    schemas = openapi_document()["components"]["schemas"]
    for model, field in [
        ("OrderPage", "summary"),
        ("OrderSummary", "item_lines"),
        ("OrderCreateRequest", "contact"),
        ("Order", "payment_status"),
    ]:
        assert schemas[model]["properties"][field]["x-kino-proposal"] is True
    assert schemas["MenuItemPatch"]["x-kino-proposal"] is True
    assert schemas["OrderQuote"]["x-kino-proposal"] is True
    assert "x-kino-proposal" not in schemas["OrderCreated"]
