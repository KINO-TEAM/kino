"""Explicit, local-only store operations revisions independent from the Core head."""

from alembic import context
from pydantic import SecretStr
from restaurant.shared.db.local_only import require_local_connection, require_local_target
from restaurant.shared.db.settings import ConnectionSettings
from sqlalchemy import create_engine, pool, text


class MigrationSettings(ConnectionSettings):
    migrator_password: SecretStr


def migrate():
    if context.is_offline_mode():
        raise RuntimeError("Online local migration required")
    settings = MigrationSettings()
    require_local_target(settings)
    engine = create_engine(
        settings.url_for("kino_migrator", settings.migrator_password),
        poolclass=pool.NullPool,
        connect_args={"connect_timeout": 5},
        hide_parameters=True,
    )
    with engine.begin() as db:
        require_local_connection(db)
        db.exec_driver_sql("SET LOCAL lock_timeout = '5s'")
        db.exec_driver_sql("LOCK TABLE public.alembic_version IN SHARE MODE")
        db.exec_driver_sql("SELECT pg_advisory_xact_lock(410722, 1)")
        if db.scalars(text("SELECT version_num FROM public.alembic_version")).all() != [
            "42c716727c9d"
        ]:
            raise RuntimeError("Unsupported Core revision for store operations")
        context.configure(
            connection=db, version_table="kino_ops_revision", version_table_schema="public"
        )
        context.run_migrations()


migrate()
