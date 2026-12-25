"""합성 포장 주문이 커밋된 직후 응답만 끊고 같은 세션에서 복구한다."""

from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integration


class LostReceipt:
    """Core의 실제 응답은 비교용으로만 보관한다. 호출자는 첫 응답을 받지 못한다."""

    def __init__(self, client):
        self.client = client
        self.saved = None

    def post(self, path, body, key):
        response = self.client.post(path, json=body, headers={"Idempotency-Key": key})
        if self.saved is None:
            assert response.status_code == 201
            self.saved = response.json()
            raise httpx.ReadError("synthetic loss after commit", request=response.request)
        return response


def test_takeout_after_commit(catalog, members, migrator_engine):
    client, root = catalog
    menu = client.post(
        root + "/menu-items",
        headers={"Idempotency-Key": str(uuid4())},
        json={"name": "데모 포장 피자", "price": {"amount": 20900, "currency": "KRW"}},
    )
    assert menu.status_code == 201
    item = {"menu_item_id": menu.json()["id"], "quantity": 2}
    body = {"fulfillment_type": "takeout", "items": [item]}
    path = root + "/orders"
    total = {"amount": 41800, "currency": "KRW"}
    quote = client.post(path + "/quote", json=body)
    assert quote.status_code == 200 and quote.json()["total"] == total
    key = str(uuid4())
    transport = LostReceipt(client)
    with pytest.raises(httpx.ReadError):
        transport.post(path, body, key)

    saved = transport.saved
    assert saved["total"] == total
    # 독립 연결에서 재시도 전에 이미 커밋되었는지 확인한다.
    with migrator_engine.connect() as db:
        assert (
            db.scalar(
                text("SELECT count(*) FROM orders.orders WHERE store_id=:store AND id=:id"),
                {"store": members["store"], "id": saved["id"]},
            )
            == 1
        )
    retry = transport.post(path, body, key)
    assert retry.status_code == 201
    assert retry.headers["Idempotent-Replayed"] == "true"
    assert retry.json() == saved
    changed = {**body, "items": [{**item, "quantity": 1}]}
    rejected = transport.post(path, changed, key)
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    response = client.get(path, params={"business_date": saved["business_date"]})
    assert response.status_code == 200
    ledger = response.json()
    assert ledger["summary"]["order_count"] == 1
    assert ledger["summary"]["total"] == total
    assert ledger["next_cursor"] is None
    [entry] = ledger["items"]
    detail = client.get(path + "/" + saved["id"])
    assert detail.status_code == 200
    for receipt in (entry, detail.json()):
        assert receipt["fulfillment_type"] == "takeout"
        for field in ("id", "order_no", "total", "business_date"):
            assert receipt[field] == saved[field]
    other = f"/v1/stores/{members['other']}/orders"
    assert client.get(other + "/" + saved["id"]).status_code == 404
    with migrator_engine.connect() as db:
        assert (
            db.scalar(
                text(
                    "SELECT count(*) FROM shared.outbox_events "
                    "WHERE store_id=:store AND aggregate_id=:id"
                ),
                {"store": members["store"], "id": saved["id"]},
            )
            == 1
        )
