"""앱 실행 계정과 migration 계정이 실제로 나뉘어 있는지 확인한다."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

pytestmark = pytest.mark.integration


@pytest.fixture
def ungranted_table(migrator_engine):
    with migrator_engine.begin() as connection:
        connection.execute(text("CREATE TABLE public.role_probe (id integer)"))
    yield "public.role_probe"
    with migrator_engine.begin() as connection:
        connection.execute(text("DROP TABLE public.role_probe"))


@pytest.mark.parametrize("engine_name", ["app_engine", "migrator_engine"])
def test_roles_cannot_bypass_database_protection(request, engine_name):
    with request.getfixturevalue(engine_name).connect() as connection:
        row = connection.execute(
            text(
                "SELECT rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb"
                " FROM pg_roles WHERE rolname = current_user"
            )
        ).one()
    expected = "kino_app" if engine_name == "app_engine" else "kino_migrator"
    assert tuple(row) == (expected, False, False, False, False)


def test_local_roles_have_no_memberships_in_either_direction(app_engine):
    with app_engine.connect() as connection:
        memberships = connection.execute(
            text(
                "SELECT roleid::regrole::text, member::regrole::text FROM pg_auth_members"
                " WHERE roleid::regrole::text IN ('kino_app', 'kino_migrator')"
                " OR member::regrole::text IN ('kino_app', 'kino_migrator')"
            )
        ).all()
    assert memberships == []


def test_app_role_owns_nothing_and_is_not_a_member_of_the_owner(app_engine):
    with app_engine.connect() as connection:
        owned = connection.scalar(
            text("SELECT count(*) FROM pg_class WHERE pg_get_userbyid(relowner) = 'kino_app'")
        )
        member = connection.scalar(
            text("SELECT pg_has_role('kino_app', 'kino_migrator', 'MEMBER')")
        )
    assert (owned, member) == (0, False)


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE public.forbidden (id integer)",
        "CREATE SCHEMA forbidden",
        "CREATE TEMPORARY TABLE forbidden (id integer)",
        "SELECT * FROM public.alembic_version",
        "UPDATE public.alembic_version SET version_num = 'x'",
        "SELECT * FROM public.role_probe",
        "INSERT INTO public.role_probe VALUES (1)",
        "DROP TABLE public.role_probe",
    ],
)
def test_app_role_is_denied_schema_changes_and_ungranted_tables(
    app_engine, ungranted_table, statement
):
    with app_engine.connect() as connection, pytest.raises(ProgrammingError) as error:
        connection.execute(text(statement))
    assert error.value.orig.sqlstate == "42501"  # insufficient_privilege
