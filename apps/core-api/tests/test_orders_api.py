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
    too_many = order(item, ok)
    too_many["items"][0]["options"][0]["quantity"] = 11
    for path in (root + "/orders/quote", root + "/orders"):
        for bad in (order(item, ok, ok), too_many):
            rejected = post(c, path, bad)
            assert rejected.status_code == 422 and rejected.json()["code"] == "VALIDATION_FAILED"
        assert post(c, path, order(item)).json()["code"] == "OPTION_SELECTION_INVALID"
        assert post(c, path, order(item, str(uuid4()))).json()["code"] == "OPTION_SELECTION_INVALID"
        sold = post(c, path, order(item, out))
        assert sold.status_code == 409 and sold.json()["code"] == "OPTION_SOLD_OUT"
        response = post(c, path, body).json()
        assert response["total"]["amount"] == 40800
    line = c.get(root + "/orders/" + response["id"]).json()["items"][0]
    assert line["selected_options"][0]["quantity"] == 2
    page = c.get(root + "/orders", params={"business_date": response["business_date"]}).json()
    assert page["items"][0]["item_lines"][0]["option_names"] == ["0×2"]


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
        detail = restarted.get(path + "/" + saved["id"]).json()
        assert all(detail[k] == v for k, v in saved.items())
    assert counts(migrator_engine, members) == [1, 1, 0, 2, 2, 2]


def test_read_only_recovery_after_restart(catalog, migrated_database, migrator_engine, members):
    from datetime import timedelta

    from core_api.main import create_app
    from fastapi.testclient import TestClient
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens
    from restaurant.shared.idempotency import InputHasher, expires_at

    first, root = catalog
    group = post(
        first,
        root + "/option-groups",
        dict(
            name="토핑",
            min_select=1,
            max_select=1,
            options=[dict(name="치즈", price_delta=dict(amount=500, currency="KRW"))],
        ),
    ).json()
    item = menu(first, root, option_group_ids=[group["id"]])
    data = order(item, group["options"][0]["id"])
    path = root + "/orders"
    key = "lost-acceptance"
    created = post(first, path, data, key)
    assert created.status_code == 201
    original = first.get(path + "/" + created.json()["id"]).json()
    with migrator_engine.begin() as db:
        db.execute(
            text("UPDATE catalog.menu_items SET price_amount=24000 WHERE store_id=:store"),
            members,
        )
        db.execute(
            text("UPDATE catalog.options SET price_delta_amount=1000 WHERE store_id=:store"),
            members,
        )

    def evidence():
        with migrator_engine.connect() as db:
            row = db.execute(
                text(
                    "SELECT id, succeeded_at, expires_at FROM shared.idempotency_records "
                    "WHERE store_id=:store AND actor_id=:owner AND operation='orders.order.create'"
                ),
                members,
            ).one()
        assert row.expires_at == expires_at(row.succeeded_at)
        return row, counts(migrator_engine, members)

    before = evidence()
    # The second client only knows the submitted key and body, never the order UUID.
    tokens = DevTokens(SecretStr("t" * 40))
    rotated = InputHasher(2, {1: b"h" * 32, 2: b"r" * 32})
    with TestClient(
        create_app(migrated_database, tokens, input_hasher=rotated, order_recovery=True)
    ) as second:
        token = tokens.issue(members["owner"], valid_for=timedelta(hours=1))
        second.headers["Authorization"] = f"Bearer {token}"
        for client in (second, first, second):
            recovered = post(client, path + "/recover", data, key)
            assert recovered.status_code == 200 and recovered.json() == original
            assert recovered.json()["version"] == 1
            assert recovered.json()["items"][0]["unit_price"]["amount"] == 20500
        changed = post(second, path + "/recover", dict(data, utensils_needed=False), key)
        assert (changed.status_code, changed.json()["code"]) == (422, "IDEMPOTENCY_KEY_REUSED")
        second.app.state.input_hasher = InputHasher(2, {2: b"r" * 32})
        assert post(second, path + "/recover", data, key).status_code == 409
    assert evidence() == before


def test_recovery_scoped_to_creator_store_and_current_membership(catalog, members, migrator_engine):
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens

    client, root = catalog
    data = order(menu(client, root))
    path = root + "/orders"
    tokens = DevTokens(SecretStr("t" * 40))

    def login(actor):
        client.headers["Authorization"] = "Bearer " + tokens.issue(members[actor])

    login("both")
    saved = post(client, path, data, "a").json()
    before = counts(migrator_engine, members)
    other = f"/v1/stores/{members['other']}/orders/recover"
    for actor, endpoint, status in (
        ("both", other, 409),
        ("owner", path + "/recover", 409),
        ("staff", other, 404),
    ):
        login(actor)
        result = post(client, endpoint, data, "a")
        assert result.status_code == status and saved["id"] not in result.text
    login("both")
    assert post(client, path + "/recover", data, "a").json()["id"] == saved["id"]
    with migrator_engine.begin() as db:
        db.execute(
            text("DELETE FROM access.memberships WHERE store_id=:store AND user_id=:both"),
            members,
        )
    assert post(client, path + "/recover", data, "a").status_code == 404
    assert counts(migrator_engine, members) == before
    assert counts(migrator_engine, dict(store=members["other"])) == [0] * 6


def test_unknown_busy_rejected_and_expired_keys_never_create(catalog, members, migrator_engine):
    from restaurant.shared.db.writes import WriteScope, try_lock

    client, root = catalog
    path = root + "/orders"
    item = post(
        client,
        root + "/menu-items",
        dict(name="콤비", price=dict(amount=20000, currency="KRW")),
        "other-operation",
    ).json()["id"]
    data = order(item)
    rejected = order(str(uuid4()))
    assert post(client, path, rejected, "rejected").status_code == 422
    assert post(client, path, data, "expired").status_code == 201
    with migrator_engine.begin() as db:
        db.execute(
            text(
                "UPDATE shared.idempotency_records SET expires_at=now() "
                "WHERE store_id=:store AND actor_id=:owner AND idempotency_key='expired'"
            ),
            members,
        )
    before = counts(migrator_engine, members)
    with migrator_engine.begin() as db:
        scope = WriteScope(members["store"], members["owner"])
        assert try_lock(db, scope, "orders.order.create", "busy")
        for key, body, code in (
            ("missing", data, "IDEMPOTENCY_RESULT_UNAVAILABLE"),
            ("other-operation", data, "IDEMPOTENCY_RESULT_UNAVAILABLE"),
            ("rejected", rejected, "IDEMPOTENCY_RESULT_UNAVAILABLE"),
            ("expired", data, "IDEMPOTENCY_KEY_EXPIRED"),
            ("busy", data, "IDEMPOTENCY_IN_PROGRESS"),
        ):
            result = post(client, path + "/recover", body, key)
            assert (result.status_code, result.json()["code"]) == (409, code)
            assert "items" not in result.json()
    assert counts(migrator_engine, members) == before


@pytest.mark.parametrize(
    "corrupt",
    [
        "UPDATE orders.orders SET version=2",
        "UPDATE orders.order_items SET quantity=1, line_total_amount=unit_price_amount",
        "UPDATE shared.idempotency_records SET result_status=200",
        "UPDATE shared.idempotency_records SET result_version=9",
        """UPDATE shared.idempotency_records SET result_body=result_body || '{"memo":"probe"}'""",
    ],
)
def test_recovery_never_accepts_inconsistent_records(
    catalog, members, migrator_engine, corrupt, caplog
):
    client, root = catalog
    path = root + "/orders"
    data = order(menu(client, root))
    saved = post(client, path, data, "inconsistent").json()
    before = counts(migrator_engine, members)
    with migrator_engine.begin() as db:
        where = " WHERE store_id=:store"
        if "shared." in corrupt:
            where += " AND operation='orders.order.create'"
        db.execute(text(corrupt + where), members)
    failed = post(client, path + "/recover", data, "inconsistent")
    assert (failed.status_code, failed.json()["code"]) == (409, "IDEMPOTENCY_RESULT_UNAVAILABLE")
    assert saved["id"] not in failed.text and "probe" not in failed.text + caplog.text
    assert counts(migrator_engine, members) == before


def test_unsupported_fields_never_become_an_order(catalog, migrator_engine, members):
    c, root = catalog
    data = dict(order(menu(c, root)), memo="synthetic-only")
    path = root + "/orders"
    assert c.post(path, json=data).status_code == 400
    denied = post(c, path, data, "memo")
    assert denied.status_code == 422 and denied.json()["code"] == "ORDER_FIELDS_UNSUPPORTED"
    assert "synthetic-only" not in denied.text
    assert counts(migrator_engine, members) == [0, 0, 0, 2, 1, 1]


def test_ledger_all_day_totals_and_private_summary(catalog, migrator_engine, members):
    c, root = catalog
    path = root + "/orders"
    item = menu(c, root)
    saved = [post(c, path, order(item)).json() for _ in range(3)]
    with migrator_engine.begin() as db:
        db.execute(
            text("UPDATE catalog.menu_items SET name='new',price_amount=30000 WHERE id=:id"),
            {"id": item},
        )
    first = c.get(path, params={"limit": 2})
    assert first.status_code == 200, first.text
    page = first.json()
    assert [o["id"] for o in page["items"]] == [s["id"] for s in saved[::-1][:2]]
    assert page["business_date"] == saved[0]["business_date"]
    stats = page["summary"]
    assert stats["order_count"] == 3 and stats["total"]["amount"] == 120000
    assert stats["unpaid"]["order_count"] == 3
    for key in ("by_channel", "by_hour", "by_fulfillment"):
        assert sum(d["order_count"] for d in stats[key]) == 3
    entry = page["items"][0]
    assert entry["item_count"] == 2 and entry["has_note"] is False
    assert entry["item_lines"] == [{"name": "콤비", "quantity": 2, "option_names": []}]
    assert not {"memo", "contact", "store_request", "rider_request", "created_by"} & entry.keys()
    more = c.get(path, params={"cursor": page["next_cursor"], "limit": 2}).json()
    assert more["summary"] == stats and more["next_cursor"] is None
    assert [o["id"] for o in more["items"]] == [saved[0]["id"]]
    detail = c.get(path + "/" + saved[0]["id"]).json()
    assert detail["items"][0]["name"] == "콤비"
    assert detail["items"][0]["unit_price"]["amount"] == 20000
    assert all(detail[key] == val for key, val in saved[0].items())
    assert detail["created_by"]["actor_id"] == str(members["owner"])
    for params in (
        {"cursor": page["next_cursor"], "payment_status": "unpaid"},
        {"cursor": page["next_cursor"], "business_date": "2001-02-03"},
        {"cursor": "invalid"},
        {"limit": 0},
        {"limit": 101},
        {"business_date": "2026-11-31"},
    ):
        assert c.get(path, params=params).status_code == 422
    empty = c.get(path, params={"business_date": "2001-02-03"}).json()
    assert not empty["items"] and empty["summary"]["total"]["amount"] == 0
    assert c.get(path, params={"payment_status": "paid"}).json()["items"] == []


def test_unknown_cross_store_id_and_cursor(catalog, members):
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens

    c, root = catalog
    item = menu(c, root)
    path = root + "/orders"
    created = post(c, path, order(item)).json()
    post(c, path, order(item))
    cursor = c.get(path, params={"limit": 1}).json()["next_cursor"]
    c.headers["Authorization"] = f"Bearer {DevTokens(SecretStr('t' * 40)).issue(members['both'])}"
    other = f"/v1/stores/{members['other']}/orders"
    for key in (created["id"], str(uuid4())):
        response = c.get(other + "/" + key)
        assert response.status_code == 404
        assert response.json()["code"] == "ORDER_NOT_FOUND"
    assert c.get(other, params={"cursor": cursor}).status_code == 422
    assert c.get(other).json()["summary"]["order_count"] == 0


def test_staff_reads_and_creates_only_in_assigned_store(catalog, members):
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens

    c, root = catalog
    body = order(menu(c, root))
    staff = DevTokens(SecretStr("t" * 40)).issue(members["staff"])
    c.headers["Authorization"] = f"Bearer {staff}"
    own = root + "/orders"
    assert c.post(own + "/quote", json=body).status_code == 200
    receipt = post(c, own, body)
    assert receipt.status_code == 201
    key = receipt.json()["id"]
    assert c.get(own + "/" + key).json()["id"] == key
    other = f"/v1/stores/{members['other']}/orders"
    for response in (
        c.get(other),
        c.get(other + "/" + key),
        post(c, other, body),
        post(c, other + "/quote", body),
    ):
        assert response.status_code == 404 and response.json()["code"] == "STORE_NOT_FOUND"


@pytest.mark.parametrize("name", ["ExpiredKey", "ResultUnavailable"])
def test_unknown_order_status_never_suggests_blind_resubmit(catalog, monkeypatch, name):
    from restaurant.shared import idempotency
    from restaurant.workflows.public import OrderService

    def reject(*args, **kwargs):
        raise getattr(idempotency, name)

    monkeypatch.setattr(OrderService, "create", reject)
    c, root = catalog
    result = post(c, root + "/orders", order(str(uuid4())))
    assert result.status_code == 409
    assert "장부" in result.json()["detail"]


def test_ledger_bounds_ties_and_korean_hour_order(catalog, migrator_engine, members):
    c, root = catalog
    path = root + "/orders"
    item = menu(c, root)
    data = order(item)
    ids = [post(c, path, data).json()["id"] for _ in range(3)]
    with migrator_engine.begin() as db:
        db.execute(
            text("UPDATE access.stores SET business_day_cutoff='05:00' WHERE id=:store"), members
        )
        for key, when in zip(
            ids, ["2001-02-03 23:00+09", "2001-02-04 03:00+09", "2001-02-04 03:00+09"], strict=True
        ):
            db.execute(
                text(
                    "UPDATE orders.orders SET business_date='2001-02-03',"
                    " ordered_at=CAST(:when AS timestamptz) WHERE store_id=:store AND id=:id"
                ),
                dict(store=members["store"], when=when, id=key),
            )
    params = {"business_date": "2001-02-03", "limit": 1}
    seen = []
    for _ in range(3):
        page = c.get(path, params=params).json()
        seen.append(page["items"][0]["id"])
        assert [x["hour"] for x in page["summary"]["by_hour"]] == [23, 3]
        params["cursor"] = page["next_cursor"]
    assert params["cursor"] is None
    assert seen == sorted(ids[1:], reverse=True) + [ids[0]]
