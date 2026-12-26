from uuid import uuid4

import pytest
from core_api.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr
from restaurant.access.public import DevTokens
from restaurant.shared.idempotency import InputHasher
from sqlalchemy import text


@pytest.fixture
def members(migrator_engine):
    ids = {name: uuid4() for name in ("store", "other", "owner", "staff", "both")}
    with migrator_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO access.stores (id, name, created_at)"
                " VALUES (:a, 'A', now()), (:b, 'B', now())"
            ),
            {"a": ids["store"], "b": ids["other"]},
        )
        for user in ("owner", "staff", "both"):
            connection.execute(
                text(
                    "INSERT INTO access.users (id, display_name, created_at) VALUES (:u, :n, now())"
                ),
                {"u": ids[user], "n": user},
            )
        # both는 첫 매장의 사장이면서 다른 매장의 직원이다.
        for store, user, role in (
            ("store", "owner", "owner"),
            ("store", "staff", "staff"),
            ("store", "both", "owner"),
            ("other", "both", "staff"),
        ):
            connection.execute(
                text(
                    "INSERT INTO access.memberships (store_id, user_id, role, created_at)"
                    " VALUES (:s, :u, :r, now())"
                ),
                {"s": ids[store], "u": ids[user], "r": role},
            )
    yield ids
    with migrator_engine.begin() as connection:
        for table, column in (("memberships", "store_id"), ("stores", "id"), ("users", "id")):
            connection.execute(
                text(f"DELETE FROM access.{table} WHERE {column} = ANY(:ids)"),
                {"ids": list(ids.values())},
            )


@pytest.fixture
def catalog(migrated_database, members, migrator_engine):
    store = members["store"]
    tokens = DevTokens(SecretStr("t" * 40))
    try:
        with TestClient(
            create_app(
                migrated_database,
                token_verifier=tokens,
                order_recovery=True,
                input_hasher=InputHasher(active=1, keys={1: b"h" * 32}),
            )
        ) as client:
            client.headers.update({"Authorization": f"Bearer {tokens.issue(members['owner'])}"})
            yield client, f"/v1/stores/{store}"
    finally:
        with migrator_engine.begin() as db:
            for table in (
                "shared.idempotency_records",
                "shared.audit_entries",
                "shared.outbox_events",
                "orders.order_item_options",
                "orders.order_adjustments",
                "orders.order_items",
                "orders.orders",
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
