"""첫 주문 경로. 로컬 테스트 DB에서 서로 다른 두 매장과 두 앱 연결을 사용한다."""

from uuid import uuid4

import pytest
from core_api.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr
from restaurant.access.public import DevTokens
from restaurant.shared.idempotency import InputHasher
from sqlalchemy import text


@pytest.mark.integration
def test_first_order_without_agent(catalog, migrator_engine, migrated_database, members):
    first, root = catalog
    orders = root + "/orders"
    group = first.post(
        root + "/option-groups",
        headers={"Idempotency-Key": str(uuid4())},
        json=dict(
            name="도우",
            min_select=1,
            max_select=1,
            options=[dict(name="치즈", price_delta=dict(amount=1000, currency="KRW"))],
        ),
    )
    assert group.status_code == 201
    option = group.json()["options"][0]["id"]
    menu = first.post(
        root + "/menu-items",
        headers={"Idempotency-Key": str(uuid4())},
        json={
            "name": "검증 메뉴",
            "price": {"currency": "KRW", "amount": 23900},
            "option_group_ids": [group.json()["id"]],
        },
    )
    assert menu.status_code == 201
    item = menu.json()["id"]
    body = {"items": [{"menu_item_id": item, "quantity": 1, "options": [{"option_id": option}]}]}
    key = {"Idempotency-Key": str(uuid4())}
    invalid = {"items": [{"menu_item_id": item, "quantity": 1}]}
    assert (
        first.post(orders, json=invalid, headers={"Idempotency-Key": str(uuid4())}).json()["code"]
        == "OPTION_SELECTION_INVALID"
    )
    price = first.post(orders + "/quote", json=body).json()["total"]
    placed = first.post(orders, headers=key, json=body)
    assert placed.status_code == 201
    saved = placed.json()
    assert saved["total"] == price == {"currency": "KRW", "amount": 24900}
    with migrator_engine.begin() as db:
        db.execute(
            text(
                "UPDATE catalog.options SET name='새 옵션',price_delta_amount=2000 "
                "WHERE store_id=:s AND id=:i"
            ),
            dict(s=members["store"], i=option),
        )
        db.execute(
            text(
                "UPDATE catalog.menu_items SET price_amount=31000, name='새 메뉴' "
                "WHERE store_id=:s AND id=:i"
            ),
            dict(s=members["store"], i=item),
        )

    auth = DevTokens(SecretStr("t" * 40))

    def as_user(name):
        return {"Authorization": "Bearer " + auth.issue(members[name])}

    app = create_app(
        migrated_database, token_verifier=auth, input_hasher=InputHasher(1, {1: b"h" * 32})
    )
    with TestClient(app) as second:
        second.headers.update(as_user("owner"))
        changed = second.post(orders + "/quote", json=body)
        assert changed.json()["total"]["amount"] == 33000
        retried = second.post(orders, json=body, headers=key)
        assert retried.headers["Idempotent-Replayed"] == "true"
        assert retried.json() == saved
        detail = second.get(orders + "/" + saved["id"]).json()
        assert {field: detail[field] for field in saved} == saved
        assert detail["items"][0]["name"] == "검증 메뉴"
        assert detail["items"][0]["unit_price"] == price
        original = detail["items"][0]["selected_options"][0]
        assert original["name"] == "치즈" and original["price_delta"]["amount"] == 1000
        day = dict(business_date=saved["business_date"])
        page = second.get(orders, params=day).json()
        assert [row["id"] for row in page["items"]] == [saved["id"]]
        assert page["summary"]["total"] == price
        second.headers.update(as_user("both"))
        other = f"/v1/stores/{members['other']}/orders"
        assert second.get(other + "/" + saved["id"]).status_code == 404
        assert second.get(other, params=day).json()["items"] == []
        denied = second.post(other, json=body, headers=key)
        assert (denied.status_code, denied.json()["code"]) == (422, "MENU_ITEM_NOT_FOUND")
        assert second.get(other, params=day).json()["items"] == []
