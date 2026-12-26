"""One synthetic line per receipt. Candidate tables only, no production edit API."""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from restaurant.access.public import AuthenticatedUser, StoreAccess
from restaurant.shared.idempotency import InputHasher, Receipt
from restaurant.workflows.public import OrderService
from sqlalchemy import text

DDL = Path(__file__).parents[1] / "fixtures/domain-db/replay.sql"


class Stale(Exception):
    """The expected order revision no longer matches."""


@dataclass(frozen=True)
class Placed:
    service: OrderService
    item: UUID
    original: dict

    @property
    def id(self):
        return UUID(self.original["id"])

    @property
    def number(self):
        return self.original["order_no"]

    @property
    def store(self):
        return self.service.store_id


def place(service, item, *, key="data01-same-key"):
    receipt = service.create(
        {"items": [{"menu_item_id": str(item), "quantity": 2}]},
        key=key,
        correlation_id=uuid4(),
        hasher=InputHasher(active=1, keys={1: b"w" * 32}),
    )
    assert isinstance(receipt, Receipt)
    return receipt


@contextmanager
def order_pair(engine, uow):
    rows = [dict(s=uuid4(), u=uuid4(), i=uuid4()) for _ in range(2)]
    with engine.begin() as db:
        assert db.scalar(text("SELECT current_database()")) == "kino_test"
        db.exec_driver_sql(DDL.read_text())
        for statement in (
            "INSERT INTO access.users(id,display_name,created_at) VALUES (:u,'sample',now())",
            "INSERT INTO access.stores(id,name,created_at) VALUES (:s,'sample',now())",
            "INSERT INTO access.memberships(store_id,user_id,role,created_at) "
            "VALUES (:s,:u,'owner',now())",
            "INSERT INTO catalog.menu_items "
            "(id,store_id,name,price_amount,sale_status,sort_order,created_at,updated_at) "
            "VALUES (:i,:s,'sample',20900,'on_sale',0,now(),now())",
        ):
            db.execute(text(statement), rows)
    try:
        orders = []
        for row in rows:
            service = OrderService(StoreAccess(uow), AuthenticatedUser(row["u"]), row["s"])
            receipt = place(service, row["i"])
            assert not receipt.replayed
            orders.append(Placed(service, row["i"], receipt.body))
        # Changing the catalog must not change the remaining line's original price.
        with engine.begin() as db:
            db.execute(text("UPDATE catalog.menu_items SET price_amount=25000 WHERE id=:i"), rows)
        yield orders
    finally:
        with engine.begin() as db:
            db.exec_driver_sql("DROP SCHEMA data01 CASCADE")
        # Test DB only: remove the synthetic stores and the audit rows they generated.
        with engine.begin() as db:
            for table in (
                "orders.order_items",
                "orders.orders",
                "shared.outbox_events",
                "shared.audit_entries",
                "shared.idempotency_records",
                "catalog.menu_items",
                "access.memberships",
            ):
                db.execute(text(f"DELETE FROM {table} WHERE store_id=:s"), rows)
            db.execute(text("DELETE FROM access.users WHERE id=:u"), rows)
            db.execute(text("DELETE FROM access.stores WHERE id=:s"), rows)


@contextmanager
def scoped(engine, order):
    with engine.begin() as db:
        assert db.scalar(text("SELECT current_user")) == "kino_app"
        db.execute(
            text("SELECT set_config('kino.store_id',:store,true)"), dict(store=str(order.store))
        )
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        yield db


def current(db, order):
    return db.execute(
        text("""
        SELECT coalesce(r.revision,o.version), coalesce(r.quantity,i.quantity),
               coalesce(r.unit_amount,i.unit_price_amount), coalesce(r.total,o.total_amount),
               (SELECT coalesce(sum(amount),0) FROM data01.entries
                WHERE (store_id,order_id)=(o.store_id,o.id)),
               (SELECT count(*) FROM data01.outbox
                WHERE (store_id,order_id)=(o.store_id,o.id))
        FROM orders.orders o
        JOIN orders.order_items i ON (i.store_id,i.order_id)=(o.store_id,o.id)
        LEFT JOIN LATERAL (
            SELECT * FROM data01.revisions WHERE (store_id,order_id)=(o.store_id,o.id)
            ORDER BY revision DESC LIMIT 1
        ) r ON true
        WHERE o.id=:order
    """),
        dict(order=order.id),
    ).one_or_none()


class KeyInProgress(ValueError):
    """The rehearsal equivalent of a concurrent-request 409, before waiting for an order."""


def locked(db, order, operation, key):
    # Use the same scope as the unique constraint, including across different orders.
    if not db.scalar(
        text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 1))"),
        dict(key=f"data01:{order.store}:{order.service.user.id}:{operation}:{key}"),
    ):
        raise KeyInProgress("Key in progress")
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        dict(key=f"data01:{order.store}:{order.id}"),
    )
    snapshot = current(db, order)
    if snapshot is None:
        raise Stale
    return snapshot


def edit(db, order, *, key, expected, qty):
    version, before, unit, _, paid, _ = locked(db, order, "edit", key)
    values = dict(
        s=order.store, o=order.id, actor=order.service.user.id, k=key, v=expected + 1, q=qty, p=unit
    )
    prior = db.execute(
        text(
            "SELECT order_id,revision,quantity FROM data01.revisions "
            "WHERE store_id=:s AND actor_id=:actor AND request_key=:k"
        ),
        values,
    ).one_or_none()
    if prior is not None:
        if prior != (order.id, expected + 1, qty):
            raise ValueError("Key reused with different input")
        return prior.revision
    if version != expected:
        raise Stale
    if paid or not 0 < qty < before:
        raise ValueError("Only an unpaid quantity decrease is in this rehearsal")
    db.execute(
        text(
            "INSERT INTO data01.revisions"
            "(store_id,order_id,actor_id,request_key,revision,quantity,unit_amount) "
            "VALUES (:s,:o,:actor,:k,:v,:q,:p)"
        ),
        values,
    )
    db.execute(
        text("INSERT INTO data01.outbox(store_id,order_id,revision) VALUES (:s,:o,:v)"), values
    )
    return expected + 1


def collect(db, order, *, key, expected, amount):
    version, _, _, total, paid, _ = locked(db, order, "collect", key)
    values = dict(
        s=order.store, o=order.id, actor=order.service.user.id, k=key, v=expected, a=amount
    )
    prior = db.execute(
        text(
            "SELECT order_id,revision,amount,entry_id FROM data01.entries "
            "WHERE store_id=:s AND actor_id=:actor AND request_key=:k"
        ),
        values,
    ).one_or_none()
    if prior is not None:
        if prior[:3] != (order.id, expected, amount):
            raise ValueError("Key reused with different input")
        return prior.entry_id
    if version != expected:
        raise Stale
    if paid + amount > total:
        raise ValueError("Exceeds current total")
    return db.scalar(
        text(
            "INSERT INTO data01.entries(store_id,order_id,actor_id,request_key,revision,amount) "
            "VALUES (:s,:o,:actor,:k,:v,:a) RETURNING entry_id"
        ),
        values,
    )
