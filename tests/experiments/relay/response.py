"""SIM-13 dispatcher with a disposable compare-and-swap record and a local receiver."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from restaurant.shared.delivery import Delivery, Dispatcher
from sqlalchemy import text

from tests.db01.domain_replay import scoped


@dataclass
class Endpoint:
    store: UUID
    event: UUID
    visible: bool = False
    calls: int = 0

    def apply_once(self, store, event):
        assert (store, event) == (self.store, self.event)
        self.calls += 1
        raise TimeoutError("Receipt lost after acceptance")

    def applied(self, store, event):
        assert (store, event) == (self.store, self.event)
        if not self.visible:
            raise TimeoutError("Lookup unavailable")
        return self.calls > 0


@dataclass
class Queue:
    engine: object
    order: object

    def load(self, store, event):
        with scoped(self.engine, self.order) as db:
            row = db.execute(
                text(
                    "SELECT attempts,status FROM data01.receipt WHERE store_id=:s AND event_id=:e"
                ),
                dict(s=store, e=event),
            ).one_or_none()
            if row:
                return Delivery(store, event, 4, *row)

    def swap(self, before, after, actor):
        with scoped(self.engine, self.order) as db:
            return (
                db.execute(
                    text("""
                UPDATE data01.receipt SET attempts=:n,status=:v
                WHERE store_id=:s AND event_id=:e AND attempts=:p AND status=:q
            """),
                    dict(
                        n=after.attempts,
                        v=after.status,
                        s=before.store,
                        e=before.event,
                        p=before.attempts,
                        q=before.status,
                    ),
                ).rowcount
                == 1
            )


def lost_ack(engine, order, other, event):
    store = order.store
    actor = uuid4()
    target = Endpoint(store, event)
    with scoped(engine, order) as db:
        db.execute(
            text("INSERT INTO data01.receipt VALUES (:s,:e,0,'ready')"), dict(s=store, e=event)
        )
    assert Queue(engine, other).load(store, event) is None
    queue = Queue(engine, order)
    original = queue.load(store, event)
    worker = Dispatcher(store, queue, target)
    assert worker.send(event) == "unknown"
    engine.dispose()
    restarted = Dispatcher(store, queue, target, frozenset([actor]))
    assert restarted.send(event) == "quarantined"
    target.visible = True
    assert restarted.retry(event, actor) == "sent"
    assert not queue.swap(original, original, None)
    assert restarted.send(event) == "sent"
    assert target.calls == queue.load(store, event).attempts == 1
    print("CHECK lost ack, lookup unavailable, late success, calls=1", flush=True)
