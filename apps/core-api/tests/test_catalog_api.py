"""Catalog API against a real, isolated PostgreSQL. No external POS calls."""

from uuid import uuid4

import pytest
from core_api.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr
from restaurant.access.public import DevTokens
from restaurant.shared.idempotency import InputHasher
from sqlalchemy import text

pytestmark = pytest.mark.integration
tokens = DevTokens(SecretStr("t" * 40))


def auth(user):
    return {"Authorization": f"Bearer {tokens.issue(user)}"}


@pytest.fixture
def catalog(migrated_database, members, migrator_engine):
    store = members["store"]
    try:
        with TestClient(
            create_app(
                migrated_database,
                token_verifier=tokens,
                input_hasher=InputHasher(active=1, keys={1: b"h" * 32}),
            )
        ) as client:
            client.headers.update(auth(members["owner"]))
            yield client, f"/v1/stores/{store}"
    finally:
        with migrator_engine.begin() as db:
            for table in (
                "shared.idempotency_records",
                "shared.audit_entries",
                "shared.outbox_events",
                "catalog.menu_item_option_groups",
                "catalog.options",
                "catalog.menu_items",
                "catalog.option_groups",
                "catalog.menu_groups",
            ):
                db.execute(
                    text(f"DELETE FROM {table} WHERE store_id = ANY(:ids)"),
                    {"ids": [store, members["other"]]},
                )


def add(client, path, body, key=None):
    response = client.post(path, headers={"Idempotency-Key": key or str(uuid4())}, json=body)
    assert response.status_code == 201, response.text
    return response


PRICE = {"currency": "KRW", "amount": 20900}
ITEM = {"name": "반반", "price": PRICE}
OPTION = {
    "name": "도우",
    "min_select": 1,
    "max_select": 1,
    "options": [{"name": "씬", "price_delta": PRICE}],
}


def test_create_menu_with_required_options_and_replay(catalog, members, migrator_engine):
    c, root = catalog
    group = add(c, root + "/menu-groups", {"name": "피자"}).json()
    option = add(c, root + "/option-groups", OPTION).json()
    assert c.get(root + "/menu-groups").json()["items"] == [group]
    assert c.get(root + "/option-groups").json()["items"] == [option]
    assert c.get(root + "/option-groups/" + option["id"]).json() == option
    path = root + "/menu-items"
    body = dict(ITEM, menu_group_id=group["id"], option_group_ids=[option["id"]])
    created = add(c, path, body, "test-create")
    repeat = add(c, path, body, "test-create")
    assert repeat.json() == created.json()
    assert repeat.headers["Idempotent-Replayed"] == "true"
    item = created.json()
    assert c.get(path).json() == {"items": [item], "next_cursor": None}
    detail = c.get(path + "/" + item["id"], headers=auth(members["staff"])).json()
    assert detail == dict(item, option_groups=[option])
    with migrator_engine.connect() as db:
        params = {"s": members["store"]}
        event = db.execute(
            text("SELECT payload FROM shared.outbox_events WHERE store_id=:s"), params
        ).scalar_one()
        assert event == dict(ITEM, menu_item_id=item["id"], sale_status="on_sale")
        assert (
            db.scalar(text("SELECT count(*) FROM shared.audit_entries WHERE store_id=:s"), params)
            == 3
        )
    bad = c.post(
        path, json=dict(body, name="다른 이름"), headers={"Idempotency-Key": "test-create"}
    )
    assert (bad.status_code, bad.json()["code"]) == (422, "IDEMPOTENCY_KEY_REUSED")


def test_store_boundaries_and_invalid_links(catalog, members):
    c, root = catalog
    path = root + "/menu-items"
    entry = add(c, path, ITEM).json()
    other = f"/v1/stores/{members['other']}/menu-items"
    assert c.get(other).status_code == 404
    assert c.get(other + "/" + entry["id"], headers=auth(members["both"])).status_code == 404
    assert c.get(other, headers=auth(members["both"])).json()["items"] == []
    headers = {"Idempotency-Key": "test-create"}
    assert c.post(path, headers=headers | auth(members["staff"]), json=ITEM).status_code == 403
    assert c.post(path, json=ITEM).status_code == 400
    wrong = c.post(path, json=dict(ITEM, option_group_ids=[str(uuid4())]), headers=headers)
    assert wrong.status_code == 422
    assert c.post(path, json=ITEM, headers=headers).json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert len(c.get(path).json()["items"]) == 1


def test_pagination_and_filter(catalog):
    c, root = catalog
    path = root + "/menu-items"
    for name, order, status in [("B", 1, "on_sale"), ("A", 0, "on_sale"), ("C", 2, "sold_out")]:
        add(c, path, dict(ITEM, name=name, sort_order=order, sale_status=status))
    first = c.get(path, params={"limit": 1, "sale_status": "on_sale"}).json()
    assert [i["name"] for i in first["items"]] == ["A"]
    second = c.get(path, params={"cursor": first["next_cursor"], "sale_status": "on_sale"}).json()
    assert [i["name"] for i in second["items"]] == ["B"]
    assert second["next_cursor"] is None
    for params in [{"limit": 0}, {"cursor": "bogus"}, {"sale_status": "bad"}, {"other": 1}]:
        assert c.get(path, params=params).status_code == 422


def test_reopen_and_replay_with_same_settings(catalog, migrated_database, members):
    client, root = catalog
    path = root + "/menu-items"
    first = add(client, path, ITEM, "retry-after-restart")
    with TestClient(
        create_app(
            migrated_database,
            token_verifier=tokens,
            input_hasher=InputHasher(active=1, keys={1: b"h" * 32}),
        )
    ) as reopened:
        reopened.headers.update(auth(members["owner"]))
        second = add(reopened, path, ITEM, "retry-after-restart")
        assert second.headers["Idempotent-Replayed"] == "true"
        assert second.json() == first.json()
        assert reopened.get(path).json()["items"] == [first.json()]


def test_reject_unstorable_fields(catalog):
    client, root = catalog
    path = root + "/menu-items"
    for body in [
        dict(ITEM, name="피자\x00"),
        dict(ITEM, price=dict(PRICE, amount=2**63)),
        dict(ITEM, sort_order=2**31),
    ]:
        error = client.post(path, headers={"Idempotency-Key": str(uuid4())}, json=body)
        assert error.status_code == 422
    assert client.get(path).json()["items"] == []


def test_auto_position_when_highest_position_is_in_use(catalog):
    client, root = catalog
    path = root + "/menu-items"
    add(client, path, dict(ITEM, sort_order=2**31 - 1))
    later = add(client, path, dict(ITEM, name="다음 메뉴"))
    assert later.json()["sort_order"] == 2**31 - 1


def test_concurrent_creation_does_not_duplicate(catalog):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    client, root = catalog
    path = root + "/menu-items"
    barrier = Barrier(2)

    def submit():
        barrier.wait(timeout=10)
        return client.post(path, json=ITEM, headers={"Idempotency-Key": "simultaneous"})

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(), range(2)))
    assert any(r.status_code == 201 for r in results)
    saved = add(client, path, ITEM, "simultaneous")
    for r in results:
        if r.status_code == 409:
            assert r.json()["code"] == "IDEMPOTENCY_IN_PROGRESS"
        else:
            assert r.status_code == 201 and r.json() == saved.json()
    assert client.get(path).json()["items"] == [saved.json()]


def test_duplicate_keys_or_foreign_scope_are_refused(catalog):
    client, root = catalog
    path = root + "/menu-items"
    repeated = client.post(
        path, json=ITEM, headers=[("Idempotency-Key", "a"), ("Idempotency-Key", "b")]
    )
    assert repeated.status_code == 400
    assert repeated.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"
    forged = client.post(
        path, json=dict(ITEM, store_id=str(uuid4())), headers={"Idempotency-Key": "b"}
    )
    assert forged.status_code == 422
    assert client.get(path).json()["items"] == []


def test_other_store_links_are_indistinguishable_from_missing(
    catalog, members, migrator_engine, migrated_database
):
    client, root = catalog
    # The dual-store member is allowed to create the foreign fixtures in B.
    with migrator_engine.begin() as db:
        db.execute(
            text("UPDATE access.memberships SET role='owner' WHERE store_id=:s AND user_id=:u"),
            {"s": members["other"], "u": members["both"]},
        )
    with TestClient(
        create_app(
            migrated_database, token_verifier=tokens, input_hasher=InputHasher(1, {1: b"h" * 32})
        )
    ) as other:
        other.headers.update(auth(members["both"]))
        base = f"/v1/stores/{members['other']}"
        group = add(other, base + "/menu-groups", {"name": "다른 분류"}).json()
        options = add(other, base + "/option-groups", OPTION).json()

    def failed(**fields):
        response = client.post(
            root + "/menu-items",
            json=dict(ITEM, **fields),
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert response.status_code == 422
        body = response.json()
        body.pop("correlation_id")
        return body

    assert failed(menu_group_id=group["id"]) == failed(menu_group_id=str(uuid4()))
    assert failed(option_group_ids=[options["id"]]) == failed(option_group_ids=[str(uuid4())])
    assert client.get(root + "/menu-items").json()["items"] == []


def test_no_hash_key_is_read_only(catalog, migrated_database, members):
    _, root = catalog
    with TestClient(create_app(migrated_database, token_verifier=tokens)) as client:
        client.headers.update(auth(members["owner"]))
        response = client.post(
            root + "/menu-items", json=ITEM, headers={"Idempotency-Key": "no-key"}
        )
        assert response.status_code == 503
        assert response.json()["code"] == "WRITE_UNAVAILABLE"
        assert client.get(root + "/menu-items").json()["items"] == []


def test_option_quantity_and_sort_boundaries(catalog):
    client, root = catalog
    assert (
        client.post(
            root + "/menu-groups",
            json={"name": "피자", "sort_order": 3},
            headers={"Idempotency-Key": "unexpected-field"},
        ).status_code
        == 422
    )
    for quantity in [-1, 11, 2**31]:
        option = dict(OPTION["options"][0], max_quantity=quantity)
        r = client.post(
            root + "/option-groups",
            json=dict(OPTION, options=[option]),
            headers={"Idempotency-Key": str(uuid4())},
        )
        assert r.status_code == 422
    assert (
        client.post(
            root + "/menu-items",
            json=dict(ITEM, sort_order=-1),
            headers={"Idempotency-Key": str(uuid4())},
        ).status_code
        == 422
    )
