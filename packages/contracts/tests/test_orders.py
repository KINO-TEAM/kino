"""Order creation, replay, list and detail use different shapes."""

from datetime import date

import pytest
from kino_contracts.orders import (
    Order,
    OrderCreated,
    OrderCreateRequest,
    OrderListQuery,
    OrderPage,
    OrderQuote,
    OrderSummary,
)
from pydantic import ValidationError

ID = "0193f0d1-4567-7890-8234-56789abcdef0"
MONEY = {"amount": 18000, "currency": "KRW"}
ITEM = {"menu_item_id": ID, "quantity": 2}
RECEIPT = {
    "id": ID,
    "order_no": 12,
    "status": "accepted",
    "channel": "pos",
    "total": MONEY,
    "ordered_at": "2026-12-16T04:12:30Z",
    "business_date": "2026-12-16",
    "version": 1,
}
LINE = ITEM | {
    "name": "불고기",
    "selected_options": [],
    "unit_price": MONEY | {"amount": 9000},
    "line_total": MONEY,
}
QUOTE = {"items": [LINE], "items_total": MONEY, "adjustments": [], "total": MONEY}
EXTRA = {
    "fulfillment_type": "takeout",
    "table_label": None,
    "payment_method": None,
    "payment_status": "unpaid",
    "customer_id": None,
}
DETAIL = (
    RECEIPT
    | QUOTE
    | EXTRA
    | {
        "items": [LINE | {"id": ID}],
        "memo": "덜 맵게",
        "contact": None,
        "store_request": None,
        "rider_request": None,
        "utensils_needed": False,
        "paid_at": None,
        "created_by": {"actor_type": "user", "actor_id": ID},
    }
)
SUMMARY = (
    {k: v for k, v in RECEIPT.items() if k != "version"}
    | EXTRA
    | {
        "has_note": True,
        "item_count": 2,
        "contact_masked": None,
        "item_lines": [{"name": "불고기", "quantity": 2, "option_names": []}],
    }
)


def test_items_keep_repeated_menu_lines_and_option_defaults():
    data = {"items": [ITEM, ITEM | {"options": [{"option_id": ID}]}]}
    order = OrderCreateRequest.model_validate(data)
    assert order.items[0].options == []
    assert order.items[1].options[0].quantity == 1
    assert order.fulfillment_type == "takeout"
    assert order.payment_status == "unpaid"
    assert order.model_dump(mode="json", exclude_unset=True) == data


@pytest.mark.parametrize(
    "change",
    [
        {"items": []},
        {"items": [ITEM | {"quantity": 0}]},
        {"items": [ITEM | {"quantity": 100}]},
        {"items": [ITEM | {"quantity": True}]},
        {"items": [ITEM | {"quantity": "2"}]},
        {"items": [ITEM | {"unit_price": MONEY}]},
        {"items": [ITEM | {"options": [{"option_id": ID}] * 2}]},
        {"items": [ITEM | {"options": [{"option_id": ID, "price_delta": MONEY}]}]},
        {"memo": "가" * 201},
        {"memo": None},
        {"store_request": "가" * 501},
        {"utensils_needed": 1},
        {"rider_request": "문 앞"},
        {"table_label": "홀 1"},
        {"fulfillment_type": "dine_in", "table_label": ""},
        {"fulfillment_type": "delivery"},
        {"fulfillment_type": "delivery", "contact": {"phone": "01000000000", "address": " "}},
        {"contact": {"store_id": ID}},
        {"contact": {"phone": "1234"}},
        {"channel": "baemin"},
        {"status": "accepted"},
        {"version": 1},
        {"store_id": ID},
        {"total": MONEY},
        {"ordered_at": RECEIPT["ordered_at"]},
        {"customer_id": "bad"},
        {"adjustments": [{"kind": "discount", "name": "연습", "amount": -1}]},
        {"adjustments": [{"kind": "delivery_fee", "name": "연습", "amount": True}]},
    ],
)
def test_invalid_create(change):
    with pytest.raises(ValidationError):
        OrderCreateRequest.model_validate({"items": [ITEM]} | change)


def test_delivery_and_dine_in():
    delivery = OrderCreateRequest.model_validate(
        {
            "items": [ITEM],
            "fulfillment_type": "delivery",
            "contact": {"phone": "010-0000-0000", "address": "예시동"},
            "rider_request": "문 앞",
        }
    )
    assert delivery.rider_request == "문 앞"
    assert (
        OrderCreateRequest.model_validate(
            {"items": [ITEM], "fulfillment_type": "dine_in", "table_label": "홀 1"}
        ).table_label
        == "홀 1"
    )


def test_replay_is_exactly_the_creation_receipt():
    result = OrderCreated.model_validate(RECEIPT)
    assert result.model_dump(mode="json") == RECEIPT
    schema = OrderCreated.model_json_schema(mode="serialization")
    assert set(schema["properties"]) == set(schema["required"]) == set(RECEIPT)
    assert not schema["additionalProperties"]
    for bad in [
        DETAIL,
        RECEIPT | {"channel": "baemin"},
        RECEIPT | {"status": "cancelled"},
        RECEIPT | {"ordered_at": 123},
        RECEIPT | {"ordered_at": "2026-12-16T12:12:12"},
        RECEIPT | {"order_no": 0},
        RECEIPT | {"version": True},
        RECEIPT | {"total": MONEY | {"memo": "private"}},
    ]:
        with pytest.raises(ValidationError):
            OrderCreated.model_validate(bad)


def test_quote_and_detail_preserve_different_line_ids():
    assert OrderQuote.model_validate(QUOTE).model_dump(mode="json") == QUOTE
    assert Order.model_validate(DETAIL).model_dump(mode="json") == DETAIL
    with pytest.raises(ValidationError):
        OrderQuote.model_validate(QUOTE | {"items": DETAIL["items"]})
    with pytest.raises(ValidationError):
        Order.model_validate(DETAIL | {"items": [LINE]})


def test_external_order_may_lack_local_links():
    opt = {
        "option_group_id": None,
        "option_group_name": "토핑",
        "option_id": None,
        "name": "추가",
        "price_rule": "sum",
        "price_delta": {"amount": 0, "currency": "KRW"},
        "quantity": 1,
    }
    line = LINE | {"id": ID, "menu_item_id": None, "selected_options": [opt]}
    Order.model_validate(DETAIL | {"channel": "baemin", "items": [line]})
    for invalid in [line, line | {"menu_item_id": ID}, line | {"selected_options": []}]:
        with pytest.raises(ValidationError):
            Order.model_validate(DETAIL | {"items": [invalid]})


def test_summary_excludes_contact_and_free_text():
    for key in ["contact", "memo", "rider_request", "store_request", "items"]:
        with pytest.raises(ValidationError):
            OrderSummary.model_validate(SUMMARY | {key: DETAIL[key]})
    stats = {"order_count": 1, "total": MONEY}
    page = OrderPage.model_validate(
        {
            "items": [SUMMARY],
            "business_date": "2026-12-16",
            "next_cursor": None,
            "summary": stats
            | {
                "by_channel": [stats | {"channel": "pos"}],
                "by_hour": [stats | {"hour": 13}],
                "by_fulfillment": [stats | {"fulfillment_type": "takeout"}],
                "unpaid": stats,
            },
        }
    )
    assert page.items[0].has_note
    assert page.summary.by_hour[0].hour == 13


def test_business_date_is_a_calendar_date():
    assert OrderListQuery(business_date="2026-12-16", limit="100").business_date == date(
        2026, 12, 16
    )
    for bad in ["2026-02-30", "2026-01-01T00:00:00Z", 0, "1711929600"]:
        with pytest.raises(ValidationError):
            OrderListQuery(business_date=bad)


def test_pos_quote_requires_option_links_and_summary_only_accepts_last_four():
    opt = {
        "option_group_id": None,
        "option_group_name": "토핑",
        "option_id": None,
        "name": "추가",
        "price_rule": "sum",
        "price_delta": {"amount": 0, "currency": "KRW"},
        "quantity": 1,
    }
    with pytest.raises(ValidationError):
        OrderQuote.model_validate(QUOTE | {"items": [LINE | {"selected_options": [opt]}]})
    contact = {"customer_name": "예*", "phone_last4": "1234", "address_short": "예시동"}
    OrderSummary.model_validate(SUMMARY | {"contact_masked": contact})
    with pytest.raises(ValidationError):
        OrderSummary.model_validate(
            SUMMARY | {"contact_masked": contact | {"phone_last4": "01000001234"}}
        )


def test_edit_quote_and_save_reference_original_line_not_order_or_price():
    from kino_contracts.orders import OrderEditQuoteRequest, OrderPatch, OrderUpdated

    row = ITEM | {"order_item_id": ID}
    edit = {"items": [row, ITEM]}
    assert (
        OrderEditQuoteRequest.model_validate(edit).model_dump(mode="json", exclude_unset=True)
        == edit
    )
    body = edit | {"expected_total": 0, "memo": "변경"}
    assert OrderPatch.model_validate(body).model_dump(mode="json", exclude_unset=True) == body
    assert OrderPatch(memo="").model_dump() == {"memo": ""}
    result = {"id": ID, "version": 2}
    assert OrderUpdated.model_validate(result).model_dump(mode="json") == result
    for invalid in [
        {},
        edit,
        {"expected_total": 100},
        body | {"items": []},
        body | {"id": ID},
        body | {"order_no": 3},
        body | {"version": 1},
        body | {"expected_total": True},
        body | {"items": [row, row]},
        body | {"items": [row | {"unit_price": MONEY}]},
        body | {"items": [row | {"order_item_id": None}]},
    ]:
        with pytest.raises(ValidationError):
            OrderPatch.model_validate(invalid)
    with pytest.raises(ValidationError):
        OrderCreateRequest.model_validate(edit)
    with pytest.raises(ValidationError):
        OrderEditQuoteRequest.model_validate({"items": [row, row]})


def test_existing_customer_delivery_uses_saved_or_explicit_order_contact():
    body = {"customer_id": ID, "items": [ITEM], "fulfillment_type": "delivery"}
    OrderCreateRequest.model_validate(body)
    OrderCreateRequest.model_validate(
        body | {"contact": {"address": "예시동", "address_detail": ""}}
    )
    for bad in [{"phone": "010AB00000000"}, {"address": " "}, {"address": None}, {"phone": None}]:
        with pytest.raises(ValidationError):
            OrderCreateRequest.model_validate(body | {"contact": bad})


@pytest.mark.parametrize("length", [7, 8, 12, 13])
def test_order_phone_digit_limits(length):
    body = {"items": [ITEM], "contact": {"phone": "0" * length}}
    if length in (8, 12):
        OrderCreateRequest.model_validate(body)
    else:
        with pytest.raises(ValidationError):
            OrderCreateRequest.model_validate(body)


def test_kitchen_reference_uses_detail_identity_not_receipt_number():
    from uuid import UUID

    from kino_contracts.six import Evidence, Kitchen, Reference, compare_reference

    store = UUID(int=1)
    detail = Order.model_validate(DETAIL)
    assert "version" not in OrderSummary.model_fields

    def selected(order: Order) -> Reference:
        return Reference(
            store_id=store,
            target=Kitchen(kind="kitchen", order_id=order.id, channel=order.channel),
            version=order.version,
        )

    evidence = Evidence(source="accepted_order", current=selected(detail))

    def compare(**changes):
        ref = selected(Order.model_validate(DETAIL | changes))
        return compare_reference(ref, evidence, authenticated_store=store)

    assert compare().status == "matched"
    assert compare(id=str(UUID(int=2))).reason == "wrong_target"
    assert compare(version=detail.version + 1).reason == "stale_version"
    assert compare(channel="baemin").reason == "wrong_target"
