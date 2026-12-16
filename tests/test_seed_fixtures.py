"""개발용 메뉴 시드가 메뉴·옵션 계약 초안 규칙을 지키는지 검사한다.

기준: docs/contracts/menu-orders-v1-draft.md 2절·2-1절.
"""

import json
import uuid
from pathlib import Path

SEED = Path(__file__).resolve().parents[1] / "fixtures" / "seed" / "pizzanews-menu.json"


def load() -> dict:
    return json.loads(SEED.read_text(encoding="utf-8"))


def is_money(value: dict) -> bool:
    return (
        set(value) == {"amount", "currency"}
        and value["currency"] == "KRW"
        and isinstance(value["amount"], int)
        and value["amount"] >= 0
    )


def test_ids_are_unique_uuids() -> None:
    seed = load()
    ids = [g["id"] for g in seed["menu_groups"]]
    ids += [m["id"] for m in seed["menu_items"]]
    for group in seed["option_groups"]:
        ids.append(group["id"])
        ids += [o["id"] for o in group["options"]]
    assert len(ids) == len(set(ids))
    for value in ids:
        uuid.UUID(value)


def test_menu_items_follow_contract() -> None:
    seed = load()
    group_ids = {g["id"] for g in seed["menu_groups"]}
    option_group_ids = {g["id"] for g in seed["option_groups"]}
    for item in seed["menu_items"]:
        assert 1 <= len(item["name"].strip()) <= 40
        assert is_money(item["price"])
        assert item["sale_status"] in {"on_sale", "sold_out"}
        assert item["menu_group_id"] in group_ids
        assert len(item["option_group_ids"]) == len(set(item["option_group_ids"]))
        assert set(item["option_group_ids"]) <= option_group_ids


def test_option_groups_follow_contract() -> None:
    for group in load()["option_groups"]:
        assert 1 <= len(group["name"]) <= 40
        assert group["options"]
        assert 0 <= group["min_select"] <= group["max_select"]
        assert 1 <= group["max_select"] <= sum(o["max_quantity"] for o in group["options"])
        assert group["price_rule"] in {"sum", "max"}
        for option in group["options"]:
            assert 1 <= len(option["name"]) <= 40
            assert is_money(option["price_delta"])
            assert option["sale_status"] in {"on_sale", "sold_out"}
            assert 1 <= option["max_quantity"] <= 10


def test_seed_has_no_platform_ids() -> None:
    assert "baemin" not in SEED.read_text(encoding="utf-8").lower()


def test_half_and_half_uses_most_expensive_flavor() -> None:
    groups = {g["name"]: g for g in load()["option_groups"]}
    assert groups["반반피자메뉴 선택"]["price_rule"] == "max"
    assert {g["price_rule"] for n, g in groups.items() if n != "반반피자메뉴 선택"} == {"sum"}
