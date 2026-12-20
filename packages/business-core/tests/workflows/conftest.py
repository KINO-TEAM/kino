"""Local PostgreSQL order shared by workflow rehearsals and contention tests."""

from uuid import uuid4

import pytest
from restaurant.access.public import AuthenticatedUser, StoreAccess
from restaurant.workflows.public import OrderService
from sqlalchemy import text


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
