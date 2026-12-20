"""Small, fixed concurrency probe. Only the local kino_test fixtures may run this."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import pytest
from restaurant.access.public import AuthenticatedUser, StoreAccess
from restaurant.shared.idempotency import InProgress, InputHasher, Receipt
from restaurant.workflows.public import OrderService
from sqlalchemy import text

pytestmark = pytest.mark.integration


@pytest.fixture
def synthetic_order(migrator_engine, unit_of_work):
    store, user, item = uuid4(), uuid4(), uuid4()
    ids = dict(s=store, u=user, i=item)
    with migrator_engine.begin() as db:
        assert db.scalar(text("SELECT current_database()")) == "kino_test"
        db.execute(
            text("INSERT INTO access.users(id,display_name,created_at) VALUES (:u,'bench',now())"),
            ids,
        )
        db.execute(
            text("INSERT INTO access.stores(id,name,created_at) VALUES (:s,'bench',now())"), ids
        )
        db.execute(
            text(
                "INSERT INTO access.memberships(store_id,user_id,role,created_at) "
                "VALUES (:s,:u,'owner',now())"
            ),
            ids,
        )
        db.execute(
            text(
                "INSERT INTO catalog.menu_items "
                "(id,store_id,name,price_amount,sale_status,sort_order,created_at,updated_at) "
                "VALUES (:i,:s,'sample',20900,'on_sale',0,now(),now())"
            ),
            ids,
        )
    try:
        yield OrderService(StoreAccess(unit_of_work), AuthenticatedUser(user), store), item
    finally:
        with migrator_engine.begin() as db:
            for table in (
                "orders.order_items",
                "orders.orders",
                "shared.outbox_events",
                "shared.audit_entries",
                "shared.idempotency_records",
                "catalog.menu_items",
                "access.memberships",
            ):
                db.execute(text(f"DELETE FROM {table} WHERE store_id=:s"), ids)
            db.execute(text("DELETE FROM access.users WHERE id=:u"), ids)
            db.execute(text("DELETE FROM access.stores WHERE id=:s"), ids)


def test_bounded_order_contention(synthetic_order, migrator_engine):
    service, item = synthetic_order
    hasher = InputHasher(active=1, keys={1: b"w" * 32})
    request = {"items": [{"menu_item_id": str(item), "quantity": 1}]}

    def submit(key):
        result = service.create(request, key=key, correlation_id=uuid4(), hasher=hasher)
        assert isinstance(result, Receipt)
        return result

    def send(key):
        gate.wait(timeout=10)
        start = perf_counter()
        try:
            receipt = submit(key)
            status = "replay" if receipt.replayed else "created"
        except InProgress:
            status = "busy"
        return (perf_counter() - start) * 1000, status

    with ThreadPoolExecutor(max_workers=4) as pool:
        for mode in ("unique", "same"):
            results = []
            for batch in range(5):
                gate = Barrier(4)
                keys = [f"order-{mode}-{batch}-{i if mode == 'unique' else 0}" for i in range(4)]
                results.extend(pool.map(send, keys, timeout=30))
                if mode == "same":
                    assert submit(keys[0]).replayed
            totals = Counter(state for _, state in results)
            assert totals["created"] == (20 if mode == "unique" else 5)
            elapsed = sorted(ms for ms, _ in results)
            print(
                f"orders {mode} n=20 p50={elapsed[9]:.2f}ms p95={elapsed[18]:.2f}ms "
                f"busy={totals['busy']} replay={totals['replay']}"
            )
    with migrator_engine.connect() as db:
        for table in (
            "orders.orders",
            "orders.order_items",
            "shared.idempotency_records",
            "shared.audit_entries",
            "shared.outbox_events",
        ):
            assert (
                db.scalar(
                    text(f"SELECT count(*) FROM {table} WHERE store_id=:s"), {"s": service.store_id}
                )
                == 25
            )
