"""Small, fixed concurrency probe. Only the local kino_test fixtures may run this."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import pytest
from restaurant.shared.idempotency import InProgress, InputHasher, Receipt
from sqlalchemy import text

pytestmark = pytest.mark.integration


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
