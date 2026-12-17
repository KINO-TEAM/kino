"""매장 격리. 앱 계정(kino_app)으로, 매장 조건을 일부러 빠뜨린 쿼리까지 확인한다."""

from datetime import time
from uuid import UUID, uuid4

import pytest
from restaurant.access.public import (
    AuthenticatedUser,
    Permission,
    PermissionDeniedError,
    Role,
    StoreAccess,
    StoreNotFoundError,
)
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

pytestmark = pytest.mark.integration

RAW_CONTEXT = text(
    "SELECT current_setting('kino.store_id', true), current_setting('kino.user_id', true)"
)


@pytest.fixture(scope="module")
def world(migrator_engine):
    """매장 A·B와 사용자. notes는 다른 모듈이 만들 매장 소속 테이블을 흉내 낸다."""
    users = ("owner_a", "staff_a", "owner_b", "both")
    ids = {name: uuid4() for name in ("store_a", "store_b", *users)}
    with migrator_engine.begin() as connection:
        for store, cutoff in (("store_a", "05:00"), ("store_b", "02:30")):
            connection.execute(
                text(
                    "INSERT INTO access.stores (id, name, business_day_cutoff, created_at)"
                    " VALUES (:id, :name, :cutoff, now())"
                ),
                {"id": ids[store], "name": store, "cutoff": cutoff},
            )
        for user in users:
            connection.execute(
                text(
                    "INSERT INTO access.users (id, display_name, created_at)"
                    " VALUES (:id, :name, now())"
                ),
                {"id": ids[user], "name": user},
            )
        for store, user, role in (
            ("store_a", "owner_a", "owner"),
            ("store_a", "staff_a", "staff"),
            ("store_b", "owner_b", "owner"),
            # 같은 사람이 매장마다 다른 역할을 가질 수 있다.
            ("store_a", "both", "owner"),
            ("store_b", "both", "staff"),
        ):
            connection.execute(
                text(
                    "INSERT INTO access.memberships (store_id, user_id, role, created_at)"
                    " VALUES (:store, :user, :role, now())"
                ),
                {"store": ids[store], "user": ids[user], "role": role},
            )
        for statement in (
            "CREATE SCHEMA isolation_probe",
            "GRANT USAGE ON SCHEMA isolation_probe TO kino_app",
            "CREATE TABLE isolation_probe.notes"
            " (store_id uuid NOT NULL, body text NOT NULL UNIQUE)",
            "GRANT SELECT, INSERT, UPDATE, DELETE ON isolation_probe.notes TO kino_app",
            "ALTER TABLE isolation_probe.notes ENABLE ROW LEVEL SECURITY",
            "CREATE POLICY store_isolation ON isolation_probe.notes"
            " USING (store_id = (SELECT public.current_store_id()))"
            " WITH CHECK (store_id = (SELECT public.current_store_id()))",
        ):
            connection.execute(text(statement))
        connection.execute(
            text("INSERT INTO isolation_probe.notes VALUES (:a, 'A'), (:b, 'B')"),
            {"a": ids["store_a"], "b": ids["store_b"]},
        )
    yield ids
    with migrator_engine.begin() as connection:
        connection.execute(text("DROP SCHEMA isolation_probe CASCADE"))
        for table, column in (("memberships", "store_id"), ("stores", "id"), ("users", "id")):
            connection.execute(
                text(f"DELETE FROM access.{table} WHERE {column} = ANY(:ids)"),
                {"ids": list(ids.values())},
            )


@pytest.fixture
def access(unit_of_work) -> StoreAccess:
    return StoreAccess(unit_of_work)


def user(world, name) -> AuthenticatedUser:
    return AuthenticatedUser(world[name])


def bodies(session) -> list[str]:
    return list(session.scalars(text("SELECT body FROM isolation_probe.notes ORDER BY body")))


def assert_no_context(connection) -> None:
    """문맥이 없으면 오류 없이 NULL이 되고 어느 테이블에서도 행이 보이지 않는다."""
    ids = connection.execute(text("SELECT public.current_store_id(), public.current_user_id()"))
    assert tuple(ids.one()) == (None, None)
    for table in ("isolation_probe.notes", "access.stores", "access.memberships"):
        assert connection.scalar(text(f"SELECT count(*) FROM {table}")) == 0


def test_member_gets_store_context(access, world):
    with access.open(user(world, "owner_b"), world["store_b"], Permission.MENU_WRITE) as store:
        assert store.store_id == world["store_b"]
        assert store.user == user(world, "owner_b")
        assert store.role is Role.OWNER
        assert store.business_day_cutoff == time(2, 30)


def test_query_without_store_condition_sees_only_own_store(access, world):
    with access.open(user(world, "staff_a"), world["store_a"], Permission.MENU_READ) as store:
        assert bodies(store.session) == ["A"]
    with access.open(user(world, "owner_b"), world["store_b"], Permission.MENU_READ) as store:
        assert bodies(store.session) == ["B"]


def test_other_store_and_missing_store_look_the_same(access, world):
    messages = set()
    for store_id in (world["store_b"], uuid4()):
        with pytest.raises(StoreNotFoundError) as caught:
            with access.open(user(world, "owner_a"), store_id, Permission.MENU_READ):
                pytest.fail("열리면 안 된다")
        messages.add(str(caught.value))
    assert len(messages) == 1


def test_unknown_user_cannot_open_a_store(access, world):
    with pytest.raises(StoreNotFoundError):
        with access.open(AuthenticatedUser(uuid4()), world["store_a"], Permission.MENU_READ):
            pytest.fail("열리면 안 된다")


def test_staff_is_denied_owner_work_before_the_block_runs(access, world):
    with pytest.raises(PermissionDeniedError):
        with access.open(user(world, "staff_a"), world["store_a"], Permission.MENU_WRITE):
            pytest.fail("열리면 안 된다")


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE isolation_probe.notes SET body = 'stolen' WHERE store_id = :other",
        "DELETE FROM isolation_probe.notes WHERE store_id = :other",
    ],
)
def test_changing_another_store_touches_nothing(access, world, statement):
    with access.open(user(world, "owner_a"), world["store_a"], Permission.MENU_WRITE) as store:
        assert store.session.execute(text(statement), {"other": world["store_b"]}).rowcount == 0
    with access.open(user(world, "owner_b"), world["store_b"], Permission.MENU_READ) as store:
        assert bodies(store.session) == ["B"]


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO isolation_probe.notes VALUES (:other, 'planted')",
        "UPDATE isolation_probe.notes SET store_id = :other",
        # 숨겨진 B의 행과 부딪히면 덮어쓰지 못하고 거부된다.
        "INSERT INTO isolation_probe.notes SELECT public.current_store_id(), 'B'"
        " ON CONFLICT (body) DO UPDATE SET body = 'stolen'",
    ],
)
def test_writing_into_another_store_is_rejected(access, world, statement):
    with pytest.raises(ProgrammingError) as caught:
        with access.open(user(world, "owner_a"), world["store_a"], Permission.MENU_WRITE) as store:
            store.session.execute(text(statement), {"other": world["store_b"]})
    assert caught.value.orig.sqlstate == "42501"
    with access.open(user(world, "owner_b"), world["store_b"], Permission.MENU_READ) as store:
        assert bodies(store.session) == ["B"]


def test_own_store_rows_can_be_written(access, world):
    """막는 테스트만으로는 policy가 모두 거부해도 통과하므로, 자기 매장 쓰기가 되는지도 본다."""
    owner, store_a = user(world, "owner_a"), world["store_a"]
    with access.open(owner, store_a, Permission.MENU_WRITE) as store:
        store.session.execute(
            text("INSERT INTO isolation_probe.notes VALUES (:id, 'draft')"), {"id": store_a}
        )
    with access.open(owner, store_a, Permission.MENU_WRITE) as store:
        renamed = text("UPDATE isolation_probe.notes SET body = 'final' WHERE body = 'draft'")
        assert store.session.execute(renamed).rowcount == 1
        assert bodies(store.session) == ["A", "final"]
    with access.open(owner, store_a, Permission.MENU_WRITE) as store:
        removed = text("DELETE FROM isolation_probe.notes WHERE body = 'final'")
        assert store.session.execute(removed).rowcount == 1


def test_context_does_not_leak_through_the_connection_pool(access, unit_of_work, world):
    pid = text("SELECT pg_backend_pid()")
    with access.open(user(world, "owner_a"), world["store_a"], Permission.MENU_READ) as store:
        first = store.session.scalar(pid)
    with unit_of_work() as session:
        assert session.scalar(pid) == first
        assert session.scalar(text("SELECT public.current_store_id()")) is None
        assert bodies(session) == []


def test_context_does_not_leak_after_a_failed_block(access, unit_of_work, world):
    with pytest.raises(RuntimeError):
        with access.open(user(world, "owner_a"), world["store_a"], Permission.MENU_READ):
            raise RuntimeError("stop")
    with unit_of_work() as session:
        assert bodies(session) == []


def test_without_store_context_nothing_is_visible_or_writable(unit_of_work, world):
    with unit_of_work() as session:
        assert bodies(session) == []
        assert session.scalar(text("SELECT count(*) FROM access.stores")) == 0
        assert session.scalar(text("SELECT count(*) FROM access.memberships")) == 0
    with pytest.raises(DBAPIError):
        with unit_of_work() as session:
            session.execute(
                text("INSERT INTO isolation_probe.notes VALUES (:id, 'x')"),
                {"id": world["store_a"]},
            )


def test_each_store_applies_its_own_role_to_the_same_user(access, world):
    both, store_a, store_b = user(world, "both"), world["store_a"], world["store_b"]
    pids = set()
    for _ in range(2):  # 같은 DB 연결에서 번갈아 열어도 역할과 매장이 섞이지 않는다.
        with access.open(both, store_a, Permission.MENU_WRITE) as store:
            assert (store.role, bodies(store.session)) == (Role.OWNER, ["A"])
            pids.add(store.session.scalar(text("SELECT pg_backend_pid()")))
        with access.open(both, store_b, Permission.MENU_READ) as store:
            assert (store.role, bodies(store.session)) == (Role.STAFF, ["B"])
            pids.add(store.session.scalar(text("SELECT pg_backend_pid()")))
        with pytest.raises(PermissionDeniedError):
            with access.open(both, store_b, Permission.MENU_WRITE):
                pytest.fail("열리면 안 된다")
    assert len(pids) == 1


def test_a_user_has_one_role_per_store(world, migrator_engine):
    second = text("INSERT INTO access.memberships VALUES (:s, :u, 'staff', now())")
    with migrator_engine.connect() as connection, pytest.raises(IntegrityError) as caught:
        connection.execute(second, {"s": world["store_a"], "u": world["both"]})
    assert caught.value.orig.sqlstate == "23505"


@pytest.fixture
def guest(world, migrator_engine):
    """매장 A의 직원. 소속을 먼저 지우는 테스트가 있어 사용자까지 여기서 치운다."""
    guest: UUID = uuid4()
    with migrator_engine.begin() as connection:
        connection.execute(
            text("INSERT INTO access.users (id, display_name, created_at) VALUES (:u, 'g', now())"),
            {"u": guest},
        )
        connection.execute(
            text("INSERT INTO access.memberships VALUES (:s, :u, 'staff', now())"),
            {"s": world["store_a"], "u": guest},
        )
    yield guest
    with migrator_engine.begin() as connection:
        connection.execute(text("DELETE FROM access.memberships WHERE user_id = :u"), {"u": guest})
        connection.execute(text("DELETE FROM access.users WHERE id = :u"), {"u": guest})


def test_removed_member_is_refused_from_the_next_request(access, world, guest, migrator_engine):
    with access.open(AuthenticatedUser(guest), world["store_a"], Permission.MENU_READ) as store:
        assert store.role is Role.STAFF
    with access.open(AuthenticatedUser(guest), world["store_a"], Permission.MENU_READ) as store:
        # 해제 전에 시작한 요청은 끝까지 처리되고, 그다음 요청부터 막힌다.
        with migrator_engine.begin() as connection:
            connection.execute(
                text("DELETE FROM access.memberships WHERE user_id = :u"), {"u": guest}
            )
        assert bodies(store.session) == ["A"]
    with pytest.raises(StoreNotFoundError):
        with access.open(AuthenticatedUser(guest), world["store_a"], Permission.MENU_READ):
            pytest.fail("열리면 안 된다")


def test_unset_context_is_null_on_a_new_connection(app_engine, world):
    """설정한 적 없는 연결에서는 current_setting이 NULL이다."""
    app_engine.dispose()
    with app_engine.connect() as connection:
        raw = connection.execute(RAW_CONTEXT).one()
        assert tuple(raw) == (None, None)
        assert_no_context(connection)


def test_context_is_an_empty_string_after_a_transaction(access, unit_of_work, world):
    """한 번 설정된 연결은 트랜잭션이 끝나면 NULL이 아니라 빈 문자열로 돌아온다."""
    with access.open(user(world, "owner_a"), world["store_a"], Permission.MENU_READ):
        pass
    with unit_of_work() as session:
        raw = session.execute(RAW_CONTEXT).one()
        assert tuple(raw) == ("", "")
        assert_no_context(session)


@pytest.mark.parametrize("value", [None, ""])
def test_context_explicitly_set_to_nothing(unit_of_work, world, value):
    with unit_of_work() as session:
        for name in ("kino.store_id", "kino.user_id"):
            session.execute(
                text("SELECT set_config(:name, :value, true)"), {"name": name, "value": value}
            )
        assert_no_context(session)


def test_malformed_context_fails_instead_of_opening_rows(unit_of_work, world):
    with pytest.raises(DBAPIError) as caught:
        with unit_of_work() as session:
            session.execute(text("SELECT set_config('kino.store_id', 'not-a-uuid', true)"))
            bodies(session)
    assert caught.value.orig.sqlstate == "22P02"


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO access.memberships (store_id, user_id, role, created_at)"
        " VALUES (gen_random_uuid(), gen_random_uuid(), 'owner', now())",
        "UPDATE access.memberships SET role = 'owner'",
        "UPDATE access.stores SET name = 'x'",
        "SELECT * FROM access.users",
    ],
)
def test_app_role_cannot_change_access_data(app_engine, world, statement):
    with app_engine.connect() as connection, pytest.raises(ProgrammingError) as caught:
        connection.execute(text(statement))
    assert caught.value.orig.sqlstate == "42501"
