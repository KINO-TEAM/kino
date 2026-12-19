"""주문 견적과 저장을 실제 격리 PostgreSQL에서 검사한다."""

from uuid import uuid4

import pytest
from kino_contracts.orders import OrderCreated, OrderQuote
from sqlalchemy import text

pytestmark = pytest.mark.integration


def post(client, path, data, key=None):
    return client.post(path, json=data, headers={"Idempotency-Key": key or str(uuid4())})


def menu(client, root, **overrides):
    response = post(
        client,
        root + "/menu-items",
        dict({"name": "콤비", "price": {"amount": 20000, "currency": "KRW"}}, **overrides),
    )
    assert response.status_code == 201
    return response.json()["id"]


def order(item, *options):
    return {
        "items": [
            {"menu_item_id": item, "quantity": 2, "options": [{"option_id": o} for o in options]}
        ]
    }


def counts(engine, members):
    with engine.connect() as db:
        return [
            db.scalar(text(f"SELECT count(*) FROM {table} WHERE store_id=:store"), members)
            for table in (
                "orders.orders",
                "orders.order_items",
                "orders.order_item_options",
                "shared.idempotency_records",
                "shared.audit_entries",
                "shared.outbox_events",
            )
        ]


def test_quote_create_replay(catalog, migrator_engine, members):
    c, root = catalog
    group = post(
        c,
        root + "/option-groups",
        {
            "name": "토핑",
            "min_select": 1,
            "max_select": 2,
            "price_rule": "max",
            "options": [
                {"name": str(x), "price_delta": {"amount": x, "currency": "KRW"}}
                for x in (500, 1500)
            ],
        },
    ).json()
    item = menu(c, root, option_group_ids=[group["id"]])
    path = root + "/orders"
    body = order(item, *(o["id"] for o in group["options"]))
    before = counts(migrator_engine, members)
    quote = c.post(path + "/quote", json=body)
    assert quote.status_code == 200, quote.text
    assert OrderQuote.model_validate(quote.json()).total.amount == 43000
    assert counts(migrator_engine, members) == before
    result = post(c, path, body, "lost-response")
    assert result.status_code == 201, result.text
    assert OrderCreated.model_validate(result.json()).total.amount == 43000
    replay = post(c, path, body, "lost-response")
    assert replay.headers["Idempotent-Replayed"] == "true"
    assert replay.json() == result.json()
    assert counts(migrator_engine, members) == [
        v + 1 if i != 2 else v + 2 for i, v in enumerate(before)
    ]
    wrong = post(c, path, order(item), "lost-response")
    assert wrong.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    with migrator_engine.connect() as db:
        event = db.execute(
            text(
                "SELECT payload FROM shared.outbox_events WHERE store_id=:store "
                "AND aggregate_id=:order_id"
            ),
            dict(store=members["store"], order_id=result.json()["id"]),
        ).scalar_one()
    assert event["items"] == [
        dict(name="콤비", menu_item_id=item, quantity=2, option_names=["500", "1500"])
    ]
    assert event["order_id"] == result.json()["id"]


def test_reprice_after_quote_and_reject_sold_out(catalog, migrator_engine, members):
    c, root = catalog
    item = menu(c, root)
    path = root + "/orders"
    data = order(item)
    assert c.post(path + "/quote", json=data).json()["total"]["amount"] == 40000
    with migrator_engine.begin() as db:
        db.execute(
            text("UPDATE catalog.menu_items SET price_amount=24000 WHERE id=:i"), {"i": item}
        )
    result = post(c, path, data, "first")
    assert result.json()["total"]["amount"] == 48000
    with migrator_engine.begin() as db:
        db.execute(
            text("UPDATE catalog.menu_items SET sale_status='sold_out' WHERE id=:i"), {"i": item}
        )
    for endpoint in (path, path + "/quote"):
        denied = post(c, endpoint, data)
        assert denied.status_code == 409
        assert denied.json()["code"] == "MENU_ITEM_SOLD_OUT"
        assert denied.json()["errors"] == [{"menu_item_id": item}]
    assert post(c, path, data, "first").json() == result.json()
    assert counts(migrator_engine, members)[0] == 1


def test_injected_price_and_unknown_menu(catalog, migrator_engine, members):
    c, root = catalog
    path = root + "/orders"
    data = order(menu(c, root))
    data["items"][0]["price"] = 1
    for endpoint in (path, path + "/quote"):
        bad = post(c, endpoint, data)
        assert bad.status_code == 422 and bad.json()["code"] == "VALIDATION_FAILED"
        unknown = post(c, endpoint, order(str(uuid4())))
        assert unknown.status_code == 422 and unknown.json()["code"] == "MENU_ITEM_NOT_FOUND"
    assert counts(migrator_engine, members)[0] == 0


@pytest.mark.parametrize(
    "table",
    [
        "orders.orders",
        "orders.order_items",
        "shared.idempotency_records",
        "shared.audit_entries",
        "shared.outbox_events",
    ],
)
def test_record_failure_undoes_every_step(catalog, migrator_engine, members, table):
    from sqlalchemy import Engine, event

    c, root = catalog
    body = order(menu(c, root))
    before = counts(migrator_engine, members)

    def fail_insert(conn, cursor, statement, parameters, context, many):
        if statement.startswith("INSERT INTO " + table + " "):
            conn.exec_driver_sql("SELECT 1/0")

    event.listen(Engine, "before_cursor_execute", fail_insert)
    try:
        result = post(c, root + "/orders", body, "retry")
        # COMMIT 이전 SQL 실패는 공통 오류 응답으로 끝나며 재실행하지 않는다.
        assert (result.status_code, result.json()["code"]) == (500, "INTERNAL_ERROR")
    finally:
        event.remove(Engine, "before_cursor_execute", fail_insert)
    assert counts(migrator_engine, members) == before
    assert post(c, root + "/orders", body, "retry").status_code == 201
    assert counts(migrator_engine, members)[0] == 1


def test_concurrent_price_change_during_write(catalog, migrator_engine, members):
    from sqlalchemy import Engine, event

    c, root = catalog
    item = menu(c, root)
    body = order(item)
    before = counts(migrator_engine, members)

    def change_catalog(conn, cursor, statement, parameters, context, many):
        if statement.startswith("INSERT INTO orders.orders "):
            with migrator_engine.begin() as db:
                db.execute(
                    text("UPDATE catalog.menu_items SET price_amount=22000 WHERE id=:id"),
                    {"id": item},
                )

    event.listen(Engine, "before_cursor_execute", change_catalog)
    try:
        result = post(c, root + "/orders", body, "same")
    finally:
        event.remove(Engine, "before_cursor_execute", change_catalog)
    assert (result.status_code, result.json()["code"]) == (409, "CATALOG_CHANGED")
    assert counts(migrator_engine, members) == [n + int(i == 3) for i, n in enumerate(before)]
    retry = post(c, root + "/orders", body, "same")
    assert retry.json()["total"]["amount"] == 44000


def test_foreign_menu_is_missing_even_for_dual_member(catalog, members, migrator_engine):
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens

    c, root = catalog
    item = menu(c, root)
    token = DevTokens(SecretStr("t" * 40)).issue(members["both"])
    c.headers["Authorization"] = f"Bearer {token}"
    path = f"/v1/stores/{members['other']}/orders"
    for endpoint in (path, path + "/quote"):
        denied = post(c, endpoint, order(item))
        assert denied.status_code == 422
        assert denied.json()["code"] == "MENU_ITEM_NOT_FOUND"
        assert denied.json()["errors"] == [{"menu_item_id": item}]
    assert counts(migrator_engine, members)[0] == 0


def test_option_availability_and_required_group(catalog):
    c, root = catalog
    group = post(
        c,
        root + "/option-groups",
        {
            "name": "치즈",
            "min_select": 1,
            "max_select": 2,
            "options": [
                {
                    "name": str(x),
                    "price_delta": {"amount": 200, "currency": "KRW"},
                    "sale_status": "sold_out" if x == 1 else "on_sale",
                    "max_quantity": 2,
                }
                for x in range(2)
            ],
        },
    ).json()
    item = menu(c, root, option_group_ids=[group["id"]])
    ok, out = (o["id"] for o in group["options"])
    body = order(item, ok)
    body["items"][0]["options"][0]["quantity"] = 2
    for path in (root + "/orders/quote", root + "/orders"):
        assert post(c, path, order(item)).json()["code"] == "OPTION_SELECTION_INVALID"
        assert post(c, path, order(item, str(uuid4()))).json()["code"] == "OPTION_SELECTION_INVALID"
        sold = post(c, path, order(item, out))
        assert sold.status_code == 409 and sold.json()["code"] == "OPTION_SOLD_OUT"
        assert post(c, path, body).json()["total"]["amount"] == 40800


def test_concurrent_submit_and_restart(catalog, migrated_database, migrator_engine, members):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from core_api.main import create_app
    from fastapi.testclient import TestClient
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens
    from restaurant.shared.idempotency import InputHasher

    c, root = catalog
    body = order(menu(c, root))
    path = root + "/orders"
    barrier = Barrier(2)

    def submit(_):
        barrier.wait(timeout=10)
        return post(c, path, body, "simultaneous-order")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, range(2)))
    saved = next(r.json() for r in results if r.status_code == 201)
    for r in results:
        if r.status_code == 409:
            assert r.json()["code"] == "IDEMPOTENCY_IN_PROGRESS"
        else:
            assert r.json() == saved
    with TestClient(
        create_app(
            migrated_database,
            token_verifier=DevTokens(SecretStr("t" * 40)),
            input_hasher=InputHasher(1, {1: b"h" * 32}),
        )
    ) as restarted:
        restarted.headers["Authorization"] = c.headers["Authorization"]
        result = post(restarted, path, body, "simultaneous-order")
        assert result.json() == saved and result.headers["Idempotent-Replayed"] == "true"
    assert counts(migrator_engine, members) == [1, 1, 0, 2, 2, 2]


def test_unsupported_fields_never_become_an_order(catalog, migrator_engine, members):
    c, root = catalog
    data = dict(order(menu(c, root)), memo="synthetic-only")
    path = root + "/orders"
    assert c.post(path, json=data).status_code == 400
    denied = post(c, path, data, "memo")
    assert denied.status_code == 422 and denied.json()["code"] == "ORDER_FIELDS_UNSUPPORTED"
    assert "synthetic-only" not in denied.text
    assert counts(migrator_engine, members) == [0, 0, 0, 2, 1, 1]
