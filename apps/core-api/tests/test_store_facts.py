from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from core_api.kitchen_channel import ChannelSettings, KitchenAccess
from core_api.kitchen_signals import Grant
from core_api.main import create_app
from fastapi.testclient import TestClient
from restaurant.inventory.public import Ingredient, Recipe
from restaurant.workflows.operating import ProductionMap
from sqlalchemy import text

pytestmark = pytest.mark.integration
ORIGIN = "https://test.invalid"
DDL = Path(__file__).resolve().parents[3] / "deploy/optional/store_operations.sql"


@pytest.fixture
def desk(catalog, members, migrated_database, migrator_engine):
    from core_api.store_facts import FactScope
    from core_api.store_runtime import StoreRuntime, mount_store_runtime

    client, root = catalog
    store = members["store"]

    def post(path, body):
        response = client.post(root + path, headers={"Idempotency-Key": str(uuid4())}, json=body)
        assert response.status_code == 201
        return UUID(response.json()["id"])

    item = post(
        "/menu-items", {"name": "SECRET_NAME", "price": {"currency": "KRW", "amount": 21000}}
    )
    app = create_app(migrated_database)
    grant = Grant(store, members["owner"], uuid4(), 7)
    state = dict(
        grant=grant,
        scope=FactScope(
            uuid4(),
            frozenset({"order", "kitchen", "inventory", "notice", "reservation", "collection"}),
        ),
        expires=datetime.now(UTC) + timedelta(minutes=3),
    )

    async def authenticate(conn):
        return KitchenAccess(state["grant"], state["expires"])

    rules = ProductionMap(store, {(item, ()): ("L", 1)}, {item: True}, {("dough", "g"): 900})
    spec = StoreRuntime(
        rules,
        members["owner"],
        ChannelSettings(ORIGIN, 4, 3, 8, 1, 3),
        authenticate,
        facts_scope=lambda g: state["scope"],
        interval=60,
    )
    with migrator_engine.begin() as db:
        assert db.exec_driver_sql("SELECT current_database()").scalar_one() == "kino_test"
        db.execute(text(DDL.read_text()))
    try:
        mount_store_runtime(app, spec)
        with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as browser:
            ops = app.state.store_worker.operations
            ops.publish(Recipe(store, "L", 1, (Ingredient("dough", "g", 415),)), "recipe")

            def place():
                order = post("/orders", {"items": [{"menu_item_id": str(item), "quantity": 1}]})
                ops.prepare(order)
                return str(order)

            yield browser, root + "/facts/7", state, place, ops
    finally:
        with migrator_engine.begin() as db:
            db.exec_driver_sql("DROP SCHEMA kino_ops CASCADE")


def question(client, url, *domains):
    body = dict(window=str(uuid4()), sheet=2, include=list(domains))
    response = client.post(url + "/questions", json=body)
    assert response.status_code == 200
    return dict(body, request_id=response.json()["request_id"])


def selected(order, revision=1):
    return dict(kind="selected", order_id=order, expected_revision=revision)


def test_question_freezes_the_latest_committed_number_and_separates_selection(desk):
    client, url, state, place, ops = desk
    one = place()
    two = place()
    q = question(client, url, "order", "kitchen", "inventory", "collection")
    anchor = client.post(url + "/anchor", json=q).json()
    place()
    assert client.post(url + "/anchor", json=q).json() == anchor
    body = dict(q, target=dict(kind="latest_accepted", acceptance_ref=anchor["acceptance_ref"]))
    response = client.post(url, json=body)
    assert response.headers["cache-control"] == "no-store"
    assert "SECRET_NAME" not in response.text
    row = response.json()
    assert row["outcome"] == "ok" and row["order_id"] == two
    assert row["facts"]["order"]["number"] == 2
    assert row["facts"]["kitchen"]["staff_confirmed"] is False
    assert row["facts"]["inventory"]["state"] == "reserved"
    assert row["facts"]["collection"]["outstanding"] == 21000
    for changed in [
        dict(sheet=3),
        dict(window=str(uuid4())),
        dict(request_id=str(uuid4())),
        dict(include=["order"]),
    ]:
        assert client.post(url, json=dict(body, **changed)).status_code == 403
    state["scope"] = replace(state["scope"], session=uuid4())
    assert client.post(url, json=body).status_code == 403
    choice = dict(question(client, url, "order"), target=selected(one))
    assert client.post(url, json=choice).json()["order_id"] == one
    stale = dict(question(client, url, "order"), target=selected(one, 2))
    assert client.post(url, json=stale).json()["outcome"] == "stale"


def test_denies_whole_request_before_returning_any_data(desk, members):
    client, url, state, place, _ = desk
    order = place()
    body = dict(question(client, url, "order"), target=selected(order))
    unknown = client.post(url, json=dict(body, target=selected(str(uuid4()))))
    other = client.post(url.replace(str(members["store"]), str(members["other"])), json=body)
    assert unknown.status_code == other.status_code == 403
    assert unknown.json() == other.json()
    assert (
        client.post(url, json=body, headers={"Origin": "https://other.invalid"}).status_code == 403
    )
    assert client.post(url, json=dict(body, role="owner")).status_code == 422
    assert client.post(url, json=dict(body, include=["order", "order"])).status_code == 422
    state["scope"] = replace(state["scope"], domains=frozenset({"order"}))
    assert (
        client.post(url, json=dict(body, include=["order", "collection"])).json() == unknown.json()
    )
    state["expires"] = datetime.now(UTC) - timedelta(seconds=1)
    assert client.post(url, json=body).status_code == 403


def test_request_cannot_be_reused_for_another_order_or_another_sheet(desk):
    client, url, _, place, _ = desk
    one, two = place(), place()
    q = question(client, url, "kitchen")
    body = dict(q, target=selected(one))
    assert client.post(url, json=body).json()["order_id"] == one
    for changed in (dict(target=selected(two)), dict(sheet=3)):
        assert client.post(url, json=dict(body, **changed)).status_code == 403
    assert client.post(url + "/anchor", json=q).status_code == 403


def test_anchors_expire_and_db_role_limits_privileged_domains(desk, members, monkeypatch):
    from core_api import store_facts

    client, url, state, place, _ = desk
    q = question(client, url, "order")
    assert client.post(url + "/anchor", json=q).json()["outcome"] == "clarify"
    one = place()
    q = question(client, url, "kitchen", "reservation")
    anchor = client.post(url + "/anchor", json=q).json()
    body = dict(q, target={"kind": "latest_accepted", "acceptance_ref": anchor["acceptance_ref"]})
    assert client.post(url, json=body).json()["outcome"] == "partial"
    later = store_facts.monotonic() + 32
    monkeypatch.setattr(store_facts, "monotonic", lambda: later)
    assert client.post(url, json=body).json() == dict(request_id=q["request_id"], outcome="stale")
    later += 40
    place()
    assert client.post(url + "/anchor", json=q).json()["outcome"] == "stale"
    state["grant"] = replace(state["grant"], user=members["staff"])
    for domain in ("collection", "inventory"):
        denied = client.post(
            url, json=dict(question(client, url, "kitchen", domain), target=selected(one))
        )
        assert denied.status_code == 403 and "facts" not in denied.json()
    assert (
        client.post(
            url, json=dict(question(client, url, "kitchen"), target=selected(one))
        ).status_code
        == 200
    )


def test_revocation_during_read_drops_result(desk, monkeypatch):
    from core_api import store_facts

    client, url, state, place, _ = desk
    order = place()
    read = store_facts.read_facts

    def revoke(*args):
        result = read(*args)
        state["grant"] = replace(state["grant"], device=uuid4())
        return result

    monkeypatch.setattr(store_facts, "read_facts", revoke)
    denied = client.post(url, json=dict(question(client, url, "order"), target=selected(order)))
    assert denied.status_code == 403 and order not in denied.text


def test_staff_confirmation_and_inventory_movement_share_one_snapshot(desk):
    from restaurant.workflows.ticket import Action

    client, url, _, place, ops = desk
    order = place()
    ops.start(UUID(order), 1, "start")

    def move(name, version):
        ops.kitchen(Action(ops.store, UUID(order), version, name, revision=1), name)

    def facts():
        payload = dict(
            question(client, url, "inventory", "kitchen", "notice"), target=selected(order)
        )
        return client.post(url, json=payload).json()["facts"]

    move("insert", 2)
    before = facts()
    assert before["inventory"]["state"] == "reserved"
    assert before["kitchen"]["state"] == "baking"
    assert before["kitchen"]["staff_confirmed"] is False
    move("staff", 3)
    after = facts()
    assert after["inventory"]["state"] == "consumed"
    assert after["kitchen"]["staff_confirmed"] is True
    assert after["notice"]["ticket_state"] == "queued"
    assert set(after) == {"kitchen", "inventory", "notice"}


def test_corrupt_ticket_does_not_echo_arbitrary_values(desk):
    client, url, _, place, ops = desk
    order = place()
    with ops._open() as (_, tx):
        ticket = tx.load(ops.store, "ticket", UUID(order))
        tx.save(ops.store, "ticket", UUID(order), replace(ticket, due="private text"))
    response = client.post(url, json=dict(question(client, url, "kitchen"), target=selected(order)))
    assert "private text" not in response.text
    assert response.status_code == 503 and response.json()["outcome"] == "unavailable"


def test_forgotten_question_id_cannot_be_bound_to_a_new_order(desk):
    client, url, _, place, _ = desk
    place()
    forgotten = dict(request_id=str(uuid4()), window=str(uuid4()), sheet=0, include=["order"])
    assert client.post(url + "/anchor", json=forgotten).status_code == 403


def test_never_expose_unrecognized_ledger_status(desk, monkeypatch):
    from types import SimpleNamespace

    from restaurant.workflows import order_changes

    client, url, _, place, _ = desk
    order = place()
    monkeypatch.setattr(
        order_changes,
        "read_collection",
        lambda *args: SimpleNamespace(version=1, status="PRIVATE", outstanding=0),
    )
    response = client.post(
        url, json=dict(question(client, url, "collection"), target=selected(order))
    )
    assert "PRIVATE" not in response.text
    assert response.status_code == 200 and response.json()["outcome"] == "partial"
    assert response.json()["facts"] == {"collection": None}


def test_real_foreign_order_and_anchor_cannot_cross_stores(
    desk, catalog, members, migrated_database, migrator_engine
):
    from core_api.store_facts import FactScope
    from core_api.store_runtime import StoreRuntime, mount_store_runtime
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens
    from restaurant.workflows.reservations import Booking

    a, url, _, place, ops = desk
    api, _ = catalog
    store, owner = members["other"], members["both"]
    with migrator_engine.begin() as db:
        db.execute(
            text("UPDATE access.memberships SET role='owner' WHERE store_id=:s AND user_id=:u"),
            {"s": store, "u": owner},
        )
    root = f"/v1/stores/{store}"
    token = DevTokens(SecretStr("t" * 40)).issue(owner)

    def add(path, body):
        res = api.post(
            root + path,
            headers={"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())},
            json=body,
        )
        assert res.status_code == 201
        return res.json()["id"]

    item = add("/menu-items", {"name": "B", "price": {"currency": "KRW", "amount": 23000}})
    order = add("/orders", {"items": [{"menu_item_id": item, "quantity": 1}]})
    grant = Grant(store, owner, uuid4(), 7)
    domains = ["order", "kitchen", "inventory", "collection", "reservation", "notice"]
    scope = FactScope(uuid4(), frozenset(domains))

    async def authenticate(conn):
        return KitchenAccess(grant, datetime.now(UTC) + timedelta(minutes=3))

    app = create_app(migrated_database)
    rules = ProductionMap(
        store, {(UUID(item), ()): ("L", 1)}, {UUID(item): True}, {("dough", "g"): 900}
    )
    mount_store_runtime(
        app,
        StoreRuntime(
            rules,
            owner,
            ChannelSettings(ORIGIN, 4, 3, 8, 1, 3),
            authenticate,
            facts_scope=lambda g: scope,
            interval=60,
        ),
    )
    with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as b:
        foreign = app.state.store_worker.operations
        foreign.publish(Recipe(store, "L", 1, (Ingredient("dough", "g", 415),)), "recipe")
        foreign.prepare(UUID(order))
        foreign.book(
            Booking(store, UUID(order), 0, datetime.now(UTC) + timedelta(hours=2)), "booking"
        )
        path = root + "/facts/7"
        qb = question(b, path, *domains)
        ref = b.post(path + "/anchor", json=qb).json()["acceptance_ref"]
        latest = dict(kind="latest_accepted", acceptance_ref=ref)
        row = b.post(path, json=dict(qb, target=latest)).json()
        assert row["order_id"] == order and row["outcome"] == "ok"
        assert row["facts"]["reservation"]["version"] == 1
        assert row["facts"]["inventory"]["state"] == "reserved"
        assert row["facts"]["collection"]["outstanding"] == 23000

        # Keep the real A path, grant and fresh A question for each attack.
        for target in (selected(str(uuid4())), selected(order), latest):
            qa = question(a, url, *domains)
            result = a.post(url, json=dict(qa, target=target))
            assert result.status_code == 403
            assert result.json() == dict(request_id=qa["request_id"], outcome="denied")
        assert a.post(url + "/anchor", json=qb).status_code == 403
        assert (
            a.post(url + "/anchor", json=question(a, url, *domains)).json()["outcome"] == "clarify"
        )
        with ops._open(read_only=True) as (_, tx):
            for key in ("booking", "stock-head", "ticket"):
                assert tx.load(ops.store, key, UUID(order)) is None
        own = place()
        qa = question(a, url, *domains)
        own_ref = a.post(url + "/anchor", json=qa).json()["acceptance_ref"]
        result = a.post(
            url, json=dict(qa, target=dict(kind="latest_accepted", acceptance_ref=own_ref))
        )
        assert result.json()["order_id"] == own and order not in result.text
