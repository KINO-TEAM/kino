"""POS가 사용하는 요청·응답의 경계값과 OpenAPI용 스키마."""

from uuid import UUID

import pytest
from kino_contracts.catalog import (
    MenuGroup,
    MenuGroupCreate,
    MenuGroupPatch,
    MenuItem,
    MenuItemCreate,
    MenuItemDetail,
    MenuItemListQuery,
    MenuItemPatch,
    OptionGroup,
    OptionGroupCreate,
    OptionSaleStatusPatch,
    SelectedOptions,
)
from kino_contracts.common import Page, PageQuery
from pydantic import TypeAdapter, ValidationError

ID = "0193f0c3-4567-7890-8234-56789abcdef0"
OTHER = "0193f0c3-4567-7890-8234-56789abcdef1"
PRICE = {"amount": 23900, "currency": "KRW"}
NEW = {"name": "  불고기피자(L)  ", "price": PRICE, "menu_group_id": None}
STAMP = {
    "id": ID,
    "version": 1,
    "created_at": "2026-12-16T04:05:00Z",
    "updated_at": "2026-12-16T13:05:00+09:00",
}
ITEM = {**NEW, **STAMP, "sale_status": "on_sale", "sort_order": 0, "option_group_ids": [OTHER]}
TOPPING = {"name": "치즈 추가", "price_delta": {"amount": 0, "currency": "KRW"}}
GROUP = {"name": "토핑", "min_select": 0, "max_select": 1, "options": [TOPPING]}


def test_menu_create_is_a_pos_request_without_server_fields():
    item = MenuItemCreate.model_validate(NEW)
    assert item.model_dump(mode="json") == {
        **NEW,
        "name": "불고기피자(L)",
        "sale_status": "on_sale",
        "option_group_ids": [],
    }
    linked = MenuItemCreate.model_validate(
        {**NEW, "option_group_ids": [OTHER, ID], "sort_order": 0}
    )
    assert linked.option_group_ids == [UUID(OTHER), UUID(ID)]
    assert linked.sort_order == 0


@pytest.mark.parametrize(
    "change",
    [
        {"name": "  "},
        {"name": "가" * 41},
        {"price": 1000},
        {"price": {"amount": 1}},
        {"price": {**PRICE, "currency": "USD"}},
        {"price": {**PRICE, "extra": 1}},
        {"sale_status": "hidden"},
        {"sort_order": -1},
        {"sort_order": True},
        {"sort_order": None},
        {"menu_group_id": ""},
        {"option_group_ids": [ID, ID]},
        {"option_group_ids": None},
        {"id": ID},
        {"version": 1},
        {"store_id": ID},
        {"description": "시드 전용"},
    ],
)
def test_reject_invalid_or_server_owned_menu_input(change):
    with pytest.raises(ValidationError):
        MenuItemCreate.model_validate(NEW | change)


@pytest.mark.parametrize("amount", [-1, 1.2, True, "1000", None])
def test_menu_and_option_require_integer_won(amount):
    money = PRICE | {"amount": amount}
    with pytest.raises(ValidationError):
        MenuItemPatch(price=money)
    with pytest.raises(ValidationError):
        OptionGroupCreate.model_validate(GROUP | {"options": [TOPPING | {"price_delta": money}]})


def test_patch_distinguishes_omission_from_clearing_the_group():
    assert MenuItemPatch(name=" 피자 ").model_dump() == {"name": "피자"}
    assert MenuItemPatch(menu_group_id=None).model_dump() == {"menu_group_id": None}
    assert MenuGroupPatch(sort_order=0).model_dump() == {"sort_order": 0}
    assert OptionSaleStatusPatch(sale_status="sold_out").model_dump() == {"sale_status": "sold_out"}
    schema = MenuItemPatch.model_json_schema()
    assert "name" not in schema.get("required", [])
    assert schema["properties"]["name"]["type"] == "string"
    assert {"type": "null"} in schema["properties"]["menu_group_id"]["anyOf"]


@pytest.mark.parametrize(
    ("model", "body"),
    [
        (MenuItemPatch, {}),
        (MenuGroupPatch, {}),
        (MenuGroupPatch, {"name": None}),
        (MenuItemPatch, {"price": None}),
        (MenuItemPatch, {"sale_status": None}),
        (MenuItemPatch, {"option_group_ids": []}),
        (MenuItemPatch, {"version": 2}),
        (MenuGroupPatch, {"sort_order": -1}),
        (MenuGroupPatch, {"description": None}),
        (OptionSaleStatusPatch, {}),
        (OptionSaleStatusPatch, {"sale_status": "sold_out", "name": "팬"}),
        (MenuGroupCreate, {"name": "피자", "description": "가" * 201}),
    ],
)
def test_reject_unsupported_changes(model, body):
    with pytest.raises(ValidationError):
        model.model_validate(body)


def test_group_create_defaults_and_selection_capacity():
    assert MenuGroupCreate(name=" 분류 ").name == "분류"
    group = OptionGroupCreate.model_validate(GROUP)
    assert (group.price_rule, group.options[0].sale_status, group.options[0].max_quantity) == (
        "sum",
        "on_sale",
        1,
    )
    multiple = OptionGroupCreate.model_validate(
        GROUP | {"max_select": 10, "options": [TOPPING | {"max_quantity": 10}]}
    )
    assert multiple.max_select == 10


@pytest.mark.parametrize(
    "change",
    [
        {"min_select": -1},
        {"max_select": 0},
        {"min_select": 2},
        {"max_select": 2},
        {"min_select": True},
        {"max_select": "1"},
        {"price_rule": "first"},
        {"options": []},
        {"options": [TOPPING | {"max_quantity": 0}]},
        {"options": [TOPPING | {"max_quantity": 11}]},
        {"options": [TOPPING | {"sort_order": 0}]},
        {"options": [TOPPING | {"id": ID}]},
    ],
)
def test_invalid_option_group_create(change):
    with pytest.raises(ValidationError):
        OptionGroupCreate.model_validate(GROUP | change)


def test_order_option_input_uses_quantity_instead_of_duplicate_ids():
    options = TypeAdapter(SelectedOptions)
    assert options.validate_python([{"option_id": ID}])[0].quantity == 1
    for entries in [
        [{"option_id": ID}, {"option_id": ID.upper()}],
        [{"option_id": ID, "quantity": 0}],
        [{"option_id": ID, "quantity": True}],
        [{"option_id": ID, "price_delta": PRICE}],
    ]:
        with pytest.raises(ValidationError):
            options.validate_python(entries)


def test_list_query_and_page_use_the_http_shape():
    assert PageQuery().limit == 50
    query = MenuItemListQuery.model_validate(
        {"limit": "100", "cursor": "NQ==", "sale_status": "sold_out"}
    )
    assert (query.limit, query.cursor, query.sale_status) == (100, "NQ==", "sold_out")
    page = Page[MenuItem].model_validate({"items": [ITEM], "next_cursor": None})
    assert page.items[0].created_at == page.items[0].updated_at
    assert "option_groups" not in page.items[0].model_dump()
    with pytest.raises(ValidationError):
        Page[MenuGroup].model_validate({"items": []})
    for query in [
        {"limit": 0},
        {"limit": "101"},
        {"limit": True},
        {"limit": "1.5"},
        {"sale_status": "hidden"},
    ]:
        with pytest.raises(ValidationError):
            MenuItemListQuery.model_validate(query)


@pytest.mark.parametrize(
    "change",
    [
        {"version": 0},
        {"created_at": "2026-12-16T04:05:00"},
        {"updated_at": 1234567890},
        {"id": "local"},
    ],
)
def test_bad_server_metadata(change):
    with pytest.raises(ValidationError):
        MenuItem.model_validate(ITEM | change)


def test_detail_matches_linked_groups_and_rejects_duplicate_option_ids():
    opt = TOPPING | {"id": ID, "sale_status": "on_sale", "sort_order": 0, "max_quantity": 1}
    group = GROUP | STAMP | {"id": OTHER, "sort_order": 0, "price_rule": "sum", "options": [opt]}
    with pytest.raises(ValidationError):
        MenuItemDetail.model_validate(ITEM)
    with pytest.raises(ValidationError):
        MenuItemDetail.model_validate(ITEM | {"option_groups": [group | {"id": ID}]})
    with pytest.raises(ValidationError):
        OptionGroup.model_validate(group | {"options": [opt, opt]})
    with pytest.raises(ValidationError):
        OptionGroup.model_validate(group | {"max_select": 2})


def test_option_groups_follow_menu_links_and_options_follow_sort_order():
    first = TOPPING | {"id": ID, "sale_status": "sold_out", "sort_order": 0, "max_quantity": 1}
    second = first | {"id": OTHER, "sort_order": 1}
    group = GROUP | STAMP | {"sort_order": 0, "price_rule": "max", "options": [first]}
    other = group | {"id": OTHER, "options": [second]}
    item = ITEM | {"option_group_ids": [OTHER, ID]}
    MenuItemDetail.model_validate(item | {"option_groups": [other, group]})
    with pytest.raises(ValidationError):
        MenuItemDetail.model_validate(item | {"option_groups": [group, other]})
    with pytest.raises(ValidationError):
        MenuItemDetail.model_validate(
            item | {"option_groups": [other, group | {"options": [second]}]}
        )
    with pytest.raises(ValidationError):
        OptionGroup.model_validate(group | {"options": [second, first]})


def test_menu_without_options_still_has_an_expanded_array():
    detail = MenuItemDetail.model_validate(ITEM | {"option_group_ids": [], "option_groups": []})
    assert detail.option_groups == []
    with pytest.raises(ValidationError):
        MenuItem.model_validate(detail.model_dump())


def test_schema_preserves_required_fields_and_request_defaults():
    for model in [MenuGroup, MenuItem, MenuItemDetail, OptionGroup]:
        schema = model.model_json_schema(mode="serialization")
        assert set(schema["required"]) == set(schema["properties"])
        assert schema["additionalProperties"] is False
    create = MenuItemCreate.model_json_schema()
    assert set(create["required"]) == {"name", "price"}
    assert create["properties"]["option_group_ids"]["uniqueItems"]
    assert MenuItemPatch.model_json_schema()["minProperties"] == 1


def test_cursor_is_omitted_or_nonempty_and_last_page_uses_null():
    assert PageQuery().cursor is None
    assert Page[MenuItem](items=[], next_cursor="NQ==").next_cursor == "NQ=="
    with pytest.raises(ValidationError):
        PageQuery(cursor="")
    with pytest.raises(ValidationError):
        Page[MenuItem](items=[], next_cursor="")
