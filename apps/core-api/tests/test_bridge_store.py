from pathlib import Path
from uuid import UUID, uuid4

import pytest
from core_api.bridge import BridgeService
from kino_contracts.bridge import BridgeRegistration, BridgeResult
from restaurant.access.public import AuthenticatedUser, StoreAccess
from restaurant.inventory.public import Ingredient, Recipe
from restaurant.workflows.operating import Operations, ProductionMap
from restaurant.workflows.relay import Relay
from restaurant.workflows.slips import Issue
from sqlalchemy import text

pytestmark = pytest.mark.integration


def test_real_journal_binds_copy_before_worker_can_claim(
    catalog, members, migrator_engine, unit_of_work
):
    from core_api.rest.pos_operations import Desk, create_pos_router
    from restaurant.workflows.operation_bridge import BridgeRead

    client, root = catalog

    def create(url, data):
        r = client.post(root + url, headers={"Idempotency-Key": str(uuid4())}, json=data)
        assert r.status_code == 201
        return UUID(r.json()["id"])

    store = members["store"]
    item = create("/menu-items", {"name": "피자", "price": {"amount": 20000, "currency": "KRW"}})
    order = create("/orders", {"items": [{"menu_item_id": str(item), "quantity": 1}]})
    rules = ProductionMap(store, {(item, ()): ("L", 1)}, {item: True}, {("도우", "g"): 900})
    ops = Operations(
        StoreAccess(unit_of_work),
        AuthenticatedUser(members["owner"]),
        store,
        rules,
        can_issue=lambda ctx: True,
    )
    session = uuid4()
    approved = [True]
    desk = Desk(
        rules,
        lambda req, user: session,
        lambda s, u, sid: (s, u, sid) == (store, members["owner"], session),
        can_read_slips=lambda ctx: True,
        bridge_read=BridgeRead(
            ops.can_issue, lambda ctx, action, item: approved[0] and action == "bridge.progress"
        ),
    )
    client.app.include_router(create_pos_router(desk))

    def read():
        result = client.get(
            f"{root}/desk/orders/{order}/slips", headers={"X-Kino-Session": str(session)}
        )
        assert result.status_code == 200 and str(device) not in result.text
        return result.json()["entries"][0]

    device = uuid4()
    calls = []

    def exchange(job, lookup):
        assert bridge.claim(job, lookup)
        calls.append(job)
        return BridgeResult(**job.model_dump(), status="printed")

    bridge = BridgeService(ops, allow=lambda *args: True, exchange=exchange)
    ddl = Path(__file__).resolve().parents[3] / "deploy/optional/store_operations.sql"
    with migrator_engine.begin() as db:
        assert db.scalar(text("select current_database()")) == "kino_test"
        db.execute(text(ddl.read_text()))
    try:
        ops.publish(Recipe(store, "L", 1, (Ingredient("도우", "g", 415),)), "recipe")
        ops.prepare(order)
        worker = Relay(ops, bridge.routes()[0])
        request = Issue(store, order, "customer")
        with pytest.raises(PermissionError):
            bridge.issue(request, "bad", uuid4())
        assert not ops.slips(order)
        assert worker.poll() == []
        bridge.registration(BridgeRegistration(store_id=store, device_id=device, action="register"))
        slip = bridge.issue(request, "good", device)
        assert bridge.issue(request, "good", device) == slip
        assert read()["device_status"] == "queued"
        assert not calls
        assert worker.poll() == ["confirmed"]
        assert bridge.progress(slip.id).status == "printed"
        assert read()["device_status"] == "printed"
        assert read()["status"] == "unknown"
        approved[0] = False
        assert "device_status" not in read()
        assert worker.poll() == []
        assert len(calls) == 1
        assert calls[0].copy_id == slip.id
    finally:
        with migrator_engine.begin() as db:
            db.exec_driver_sql("DROP SCHEMA kino_ops CASCADE")
