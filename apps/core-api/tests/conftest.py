from uuid import uuid4

import pytest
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
