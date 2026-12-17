import pytest
from alembic import command
from alembic.autogenerate import render_python_code
from alembic.script import ScriptDirectory
from restaurant.shared.db import Base, MoneyWon, UtcDateTime
from sqlalchemy import Column, Table, text

pytestmark = pytest.mark.integration

PUBLIC_ACCESS = text(
    "SELECT has_schema_privilege('kino_app', 'public', 'USAGE'),"
    " EXISTS (SELECT FROM pg_namespace, aclexplode(nspacl)"
    "         WHERE nspname = 'public' AND grantee = 0)"
)


def revision_and_access(engine):
    with engine.connect() as connection:
        revision = connection.scalar(text("SELECT version_num FROM public.alembic_version"))
        return revision, *connection.execute(PUBLIC_ACCESS).one()


def test_migrations_have_a_single_head(alembic_config):
    assert len(ScriptDirectory.from_config(alembic_config).get_heads()) == 1


def test_downgrade_to_base_and_upgrade_again(alembic_config, migrator_engine):
    head = ScriptDirectory.from_config(alembic_config).get_current_head()
    assert revision_and_access(migrator_engine) == (head, True, False)
    try:
        command.downgrade(alembic_config, "base")
        # 기본값으로 돌아가면 PUBLIC을 통해 다시 접근할 수 있다.
        assert revision_and_access(migrator_engine) == (None, True, True)
    finally:
        command.upgrade(alembic_config, "head")
    assert revision_and_access(migrator_engine) == (head, True, False)


def test_models_match_migrations(alembic_config, migrated_database):
    command.check(alembic_config)


def test_generated_migration_uses_plain_column_types(alembic_config, migrated_database):
    """공통 칸 타입이 앱 코드 이름으로 적히면 생성된 migration이 실행되지 않는다."""
    table = Table(
        "autogenerate_probe",
        Base.metadata,
        Column("price_amount", MoneyWon()),
        Column("created_at", UtcDateTime()),
    )
    generated = []

    def capture(context, revision, directives):
        render_item = context.opts["render_item"]  # migrations/env.py의 설정
        generated.append(render_python_code(directives[0].upgrade_ops, render_item=render_item))
        directives.clear()  # 파일을 만들지 않는다.

    try:
        command.revision(alembic_config, autogenerate=True, process_revision_directives=capture)
    finally:
        Base.metadata.remove(table)
    assert "sa.BigInteger()" in generated[0]
    assert "sa.DateTime(timezone=True)" in generated[0]
    assert "restaurant." not in generated[0]
