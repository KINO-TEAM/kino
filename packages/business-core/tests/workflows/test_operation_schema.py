"""Optional operational schema. The fixtures run only on dedicated local kino_test."""

from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from restaurant.workflows.operation_schema import require_store_schema
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def optional(migrator_engine):
    with migrator_engine.connect() as conn:
        assert conn.scalar(text("SELECT current_database()")) == "kino_test"
        assert conn.scalar(text("SELECT to_regnamespace('kino_ops')")) is None
        assert conn.scalar(text("SELECT to_regclass('public.kino_ops_revision')")) is None
    try:
        yield Config(str(ROOT / "deploy/optional/operations.ini"))
    finally:
        with migrator_engine.begin() as conn:
            conn.exec_driver_sql("DROP SCHEMA IF EXISTS kino_ops CASCADE")
            conn.exec_driver_sql("DROP TABLE IF EXISTS public.kino_ops_revision")


def test_opt_in_upgrade_reverse_and_repeat(optional, app_engine, migrator_engine, alembic_config):
    with app_engine.connect() as db, pytest.raises(RuntimeError):
        require_store_schema(db)
    command.upgrade(optional, "head")
    command.upgrade(optional, "head")
    command.check(alembic_config)
    with app_engine.connect() as db:
        require_store_schema(db)
    with migrator_engine.connect() as db, pytest.raises(RuntimeError):
        require_store_schema(db)
    command.downgrade(optional, "base")
    with app_engine.connect() as db, pytest.raises(RuntimeError):
        require_store_schema(db)
    command.upgrade(optional, "head")
    with app_engine.connect() as db:
        require_store_schema(db)


@pytest.mark.parametrize(
    "ddl",
    [
        "ALTER TABLE kino_ops.entries NO FORCE ROW LEVEL SECURITY",
        "ALTER POLICY store_boundary ON kino_ops.changes USING (true)",
        "CREATE POLICY broad ON kino_ops.commands TO PUBLIC USING (true)",
        "GRANT SELECT ON kino_ops.history TO kino_app",
        "GRANT UPDATE(actor_id) ON kino_ops.commands TO kino_app",
        "REVOKE UPDATE(retired) ON kino_ops.signals FROM kino_app",
        "DROP TABLE kino_ops.attempts",
        "GRANT UPDATE ON kino_ops.schema_revision TO kino_app",
        "UPDATE public.kino_ops_revision SET version_num='unknown'",
        "ALTER TABLE kino_ops.entries DROP COLUMN due_at",
    ],
)
def test_schema_drift_refuses_activation(optional, migrator_engine, app_engine, ddl):
    command.upgrade(optional, "head")
    with migrator_engine.begin() as db:
        db.exec_driver_sql(ddl)
    with app_engine.connect() as db, pytest.raises(RuntimeError):
        require_store_schema(db)


def test_legacy_sql_is_neither_adopted_nor_overwritten(optional, migrator_engine, app_engine):
    with migrator_engine.begin() as db:
        db.execute(text((ROOT / "deploy/optional/store_operations.sql").read_text()))
        previous = db.scalar(text("SELECT 'kino_ops'::regnamespace::oid"))
    with app_engine.connect() as db, pytest.raises(RuntimeError):
        require_store_schema(db)
    with pytest.raises(ProgrammingError):
        command.upgrade(optional, "head")
    with migrator_engine.connect() as db:
        assert db.scalar(text("SELECT 'kino_ops'::regnamespace::oid")) == previous
        assert db.scalar(text("SELECT to_regclass('public.kino_ops_revision')")) is None


def test_failed_reverse_preserves_rls_hidden_data(optional, migrator_engine, app_engine):
    command.upgrade(optional, "head")
    a, b = uuid4(), uuid4()
    with migrator_engine.begin() as db:
        db.execute(
            text(
                "INSERT INTO access.stores(id,name,created_at) VALUES(:a,'A',now()),(:b,'B',now())"
            ),
            dict(a=a, b=b),
        )
    try:
        with app_engine.begin() as db:
            db.execute(text("SELECT set_config('kino.store_id', :s, true)"), dict(s=str(a)))
            db.execute(
                text(
                    "INSERT INTO kino_ops.entries(store_id,kind,ref,value) VALUES (:a,'a','1','1')"
                ),
                dict(a=a),
            )
        with pytest.raises(IntegrityError, match="Store journal is not empty"):
            command.downgrade(optional, "base")
        with app_engine.begin() as db:
            require_store_schema(db)
            assert db.scalar(text("SELECT count(*) FROM kino_ops.entries")) == 0
            db.execute(text("SELECT set_config('kino.store_id', :s, true)"), dict(s=str(b)))
            assert db.scalar(text("SELECT count(*) FROM kino_ops.entries")) == 0
            db.execute(text("SELECT set_config('kino.store_id', :s, true)"), dict(s=str(a)))
            assert db.scalar(text("SELECT count(*) FROM kino_ops.entries")) == 1
    finally:
        with migrator_engine.begin() as db:
            db.exec_driver_sql("DROP SCHEMA IF EXISTS kino_ops CASCADE")
            db.execute(text("DELETE FROM access.stores WHERE id IN (:a,:b)"), dict(a=a, b=b))
