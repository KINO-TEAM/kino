from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic, sleep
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


def test_pos_through_worker_board_and_authorized_action(
    catalog, members, migrated_database, migrator_engine
):
    from core_api.store_runtime import StoreRuntime, mount_store_runtime

    client, root = catalog
    store = members["store"]

    def post(url, body):
        response = client.post(root + url, headers={"Idempotency-Key": str(uuid4())}, json=body)
        assert response.status_code == 201
        return UUID(response.json()["id"])

    item = post("/menu-items", {"name": "피자", "price": {"currency": "KRW", "amount": 21000}})
    grant = Grant(store, members["staff"], uuid4(), 9)
    active = [True]
    writable = [False]

    async def authenticate(conn):
        if active[0]:
            return KitchenAccess(grant, datetime.now(UTC) + timedelta(minutes=5))

    app = create_app(migrated_database)
    path = root + "/kitchen/9"
    rules = ProductionMap(store, {(item, ()): ("L", 1)}, {item: True}, {("도우", "g"): 900})
    from threading import Event

    from restaurant.workflows.relay import Route

    delivered = Event()

    def send(signal):
        delivered.set()
        return "confirmed"

    def routes(ops):
        if not writable[0]:
            raise ConnectionError
        return (Route("order.ready", "external_ready", send, lambda _: None),)

    spec = StoreRuntime(
        rules,
        members["owner"],
        ChannelSettings(ORIGIN, 4, 3, 8, 1, 2),
        authenticate,
        can_write=lambda g: writable[0] and g == grant,
        interval=0.1,
        routes=routes,
    )
    with migrator_engine.begin() as db:
        assert db.scalar(text("select current_database()")) == "kino_test"
        db.execute(text(DDL.read_text()))
    try:
        mount_store_runtime(app, spec)
        with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as browser:
            for headers in ({"origin": "https://other.invalid"}, {"host": "other.invalid"}):
                assert browser.get(path, headers=headers).status_code == 403
            assert browser.get(path + "?x=y").status_code == 403
            assert browser.get(path).json() == []
            service = app.state.store_worker.operations
            service.publish(Recipe(store, "L", 1, (Ingredient("도우", "g", 415),)), "recipe")
            with browser.websocket_connect(
                "wss://test.invalid" + path, headers={"origin": ORIGIN}
            ) as ws:
                order = post("/orders", {"items": [{"menu_item_id": str(item), "quantity": 1}]})
                end = monotonic() + 5
                while not browser.get(path).json() and monotonic() < end:
                    sleep(0.04)
                (row,) = browser.get(path).json()
                assert row["order"] == str(order) and row["status"] == "waiting"
                assert ws.receive_json()["payload"]["version"] == row["version"] == 1
                url = path + "/" + str(order)

                def move(name, version, key):
                    return browser.post(
                        url,
                        json={"action": name, "version": version},
                        headers={"Idempotency-Key": key},
                    ).status_code

                assert move("start", 1, "start") == 403
                writable[0] = True
                other = path.replace(str(store), str(members["other"]))
                assert browser.get(other).status_code == 403
                assert (
                    browser.post(
                        other + "/" + str(order),
                        json={"action": "start", "version": 1},
                        headers={"Idempotency-Key": "start"},
                    ).status_code
                    == 403
                )
                assert (
                    browser.post(
                        url,
                        json={"action": "start", "version": 1},
                        headers={"Idempotency-Key": "start", "Origin": "https://other.invalid"},
                    ).status_code
                    == 403
                )
                assert move("start", 1, "start") == 204
                assert move("start", 1, "start") == 204
                assert move("insert", 1, "stale") == 409
                assert move("insert", 2, "oven") == 204
                assert move("staff", 3, "done") == 204
                assert move("staff", 3, "done") == 204
                assert delivered.wait(timeout=4)
                assert service.balance("도우", "g").consumed == 415
                assert browser.get(path).json() == []
                active[0] = False
                assert move("staff", 3, "done") == 403
                assert browser.get(path).status_code == 403
        assert app.state.store_worker is None
    finally:
        with migrator_engine.begin() as db:
            db.exec_driver_sql("DROP SCHEMA kino_ops CASCADE")
