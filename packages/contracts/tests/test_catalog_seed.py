"""Exercise the POS seed as HTTP payloads, mirroring shared/api/mock/server.ts."""

import json
from pathlib import Path

from kino_contracts.catalog import (
    MenuGroup,
    MenuGroupCreate,
    MenuItem,
    MenuItemCreate,
    MenuItemDetail,
    OptionGroup,
    OptionGroupCreate,
)
from kino_contracts.common import Page

SEED = Path(__file__).resolve().parents[3] / "fixtures/seed/pizzanews-menu.json"
STAMP = {"version": 1, "created_at": "2026-12-16T04:05:00Z", "updated_at": "2026-12-16T04:05:00Z"}


def test_pos_catalog_round_trip():
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    categories = Page[MenuGroup](items=[g | STAMP for g in seed["menu_groups"]], next_cursor=None)
    category_ids = {g.id for g in categories.items}
    for group in categories.items:
        MenuGroupCreate.model_validate(group.model_dump(include={"name", "description"}))

    groups = Page[OptionGroup](items=[g | STAMP for g in seed["option_groups"]], next_cursor=None)
    by_id = {group.id: group for group in groups.items}
    assert {g.price_rule for g in groups.items} == {"sum", "max"}
    for group in groups.items:
        body = group.model_dump(
            exclude={
                "id": True,
                "created_at": True,
                "updated_at": True,
                "version": True,
                "options": {"__all__": {"id", "sort_order"}},
            }
        )
        OptionGroupCreate.model_validate(body)

    # Menu descriptions are seed-only. Menu group descriptions are part of the response.
    items = []
    for raw in seed["menu_items"]:
        body = {k: v for k, v in raw.items() if k not in {"description", "id"}}
        MenuItemCreate.model_validate(body)
        items.append(body | STAMP | {"id": raw["id"]})
    page = Page[MenuItem](items=items, next_cursor=None)
    assert page.items
    for item in page.items:
        assert item.menu_group_id is None or item.menu_group_id in category_ids
        detail = MenuItemDetail(
            **item.model_dump(), option_groups=[by_id[key] for key in item.option_group_ids]
        )
        assert MenuItemDetail.model_validate_json(detail.model_dump_json()) == detail
