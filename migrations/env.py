"""Alembic 실행 환경. migration 계정(kino_migrator)으로만 접속한다."""

import restaurant.access.repository.models  # noqa: F401
import restaurant.catalog.repository.models  # noqa: F401
import restaurant.orders.repository.models  # noqa: F401
import restaurant.shared.db.write_models  # noqa: F401
from alembic import context
from pydantic import SecretStr
from restaurant.shared.db import Base
from restaurant.shared.db.local_only import require_local_connection, require_local_target
from restaurant.shared.db.settings import ConnectionSettings
from sqlalchemy import create_engine, pool
from sqlalchemy.types import TypeDecorator

# 모듈에 ORM 모델이 생기면 위처럼 import해야 autogenerate와 `alembic check`가 본다.


class MigrationSettings(ConnectionSettings):
    """앱 설정(DatabaseSettings)과 일부러 나눴다. 앱 코드는 이 계정을 읽지 않는다."""

    migrator_user: str = "kino_migrator"
    migrator_password: SecretStr


def render_item(kind: str, item: object, autogen_context: object) -> str | bool:
    """공통 칸 타입은 실제 DB 타입으로 적는다. migration이 앱 코드 변경에 흔들리지 않는다."""
    if kind == "type" and isinstance(item, TypeDecorator):
        return f"sa.{item.impl_instance!r}"
    return False


def include_core(name, kind, parents):
    # The optional journal has a separate Alembic history. Never autogenerate a
    # destructive Core diff for tables owned by the journal.
    if kind == "schema":
        return name != "kino_ops"
    return not (kind == "table" and parents["schema_name"] is None and name == "kino_ops_revision")


def run_migrations() -> None:
    settings = MigrationSettings()
    require_local_target(settings)
    engine = create_engine(
        settings.url_for(settings.migrator_user, settings.migrator_password),
        poolclass=pool.NullPool,
        connect_args={"connect_timeout": 5},
        hide_parameters=True,
    )
    with engine.connect() as connection:
        require_local_connection(connection)
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            include_schemas=True,  # 모듈별 스키마를 쓰기로 해도 그대로 동작한다.
            render_item=render_item,
            include_name=include_core,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline SQL mode is not supported; run ./kino db migrate")
run_migrations()
