"""매장 마감 시각의 저장 규칙과 개발용 시드."""

import re
from datetime import UTC, date, datetime, time
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from restaurant.access.public import AuthenticatedUser, Permission, StoreAccess
from restaurant.orders.domain.business_date import business_date_of
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integration

SEED = Path(__file__).resolve().parents[4] / "fixtures/seed/dev-access.sql"
INSERT = (
    "INSERT INTO access.stores (id, name, business_day_cutoff, created_at)"
    " VALUES (:id, 'x', :cutoff, now())"
)


@pytest.fixture
def connection(migrator_engine):
    with migrator_engine.connect() as connection:
        yield connection
        connection.rollback()


def test_cutoff_defaults_to_five(connection):
    cutoff = connection.scalar(
        text(
            "INSERT INTO access.stores (id, name, created_at)"
            " VALUES (:id, 'x', now())"
            " RETURNING business_day_cutoff"
        ),
        {"id": uuid4()},
    )
    assert cutoff == time(5, 0)


@pytest.mark.parametrize("cutoff", ["05:00:30", "05:00:00.5", "24:00"])
def test_cutoff_is_a_minute_of_the_day(connection, cutoff):
    with pytest.raises(IntegrityError):
        connection.execute(text(INSERT), {"id": uuid4(), "cutoff": cutoff})


def test_unknown_role_is_rejected(connection):
    connection.execute(text(SEED.read_text()))
    with pytest.raises(IntegrityError):
        connection.execute(text("UPDATE access.memberships SET role = 'manager'"))


def test_cutoff_is_korean_wall_clock_time(migrator_engine, unit_of_work):
    """DB 세션은 UTC지만 마감 시각은 Asia/Seoul로 읽는다. 04:59와 05:00 KST가 갈린다."""
    ids = {"s": uuid4(), "u": uuid4()}
    with migrator_engine.begin() as connection:
        connection.execute(
            text("INSERT INTO access.stores (id, name, created_at) VALUES (:s, 'x', now())"), ids
        )
        connection.execute(
            text("INSERT INTO access.users (id, display_name, created_at) VALUES (:u, 'x', now())"),
            ids,
        )
        connection.execute(
            text(
                "INSERT INTO access.memberships (store_id, user_id, role, created_at)"
                " VALUES (:s, :u, 'staff', now())"
            ),
            ids,
        )
    try:
        with StoreAccess(unit_of_work).open(
            AuthenticatedUser(ids["u"]), ids["s"], Permission.ORDER_READ
        ) as store:
            cutoff = store.business_day_cutoff
    finally:
        with migrator_engine.begin() as connection:
            connection.execute(text("DELETE FROM access.memberships WHERE user_id = :u"), ids)
            connection.execute(text("DELETE FROM access.stores WHERE id = :s"), ids)
            connection.execute(text("DELETE FROM access.users WHERE id = :u"), ids)
    assert business_date_of(datetime(2026, 12, 16, 19, 59, tzinfo=UTC), cutoff) == date(
        2026, 12, 16
    )
    assert business_date_of(datetime(2026, 12, 16, 20, 0, tzinfo=UTC), cutoff) == date(2026, 12, 17)


def test_seed_can_run_twice_and_keeps_local_edits(connection):
    sql = SEED.read_text()
    connection.execute(text(sql))
    connection.execute(text("UPDATE access.stores SET name = '내가 바꾼 이름'"))
    connection.execute(text(sql))
    assert set(connection.scalars(text("SELECT name FROM access.stores"))) == {"내가 바꾼 이름"}
    rows = connection.execute(
        text("SELECT store_id, user_id, role FROM access.memberships ORDER BY user_id")
    ).all()
    assert [row.role for row in rows] == ["owner", "staff", "owner"]
    assert len({row.store_id for row in rows}) == 2
    assert all(isinstance(row.user_id, UUID) for row in rows)


def test_seed_users_match_the_token_command(connection):
    from scripts.dev import DEV_USERS

    connection.execute(text(SEED.read_text()))
    users = {str(id) for id in connection.scalars(text("SELECT id FROM access.users"))}
    assert set(DEV_USERS.values()) == users
    assert re.search(r"d001", SEED.read_text())
