"""PostgreSQL 통합 테스트 공통 fixture. `./kino db test`가 전용 DB를 만들고 실행한다."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from restaurant.shared.db import (
    DatabaseSettings,
    UnitOfWork,
    create_db_engine,
    create_session_factory,
)
from restaurant.shared.db.local_only import require_local_target
from sqlalchemy import Engine

ROOT = Path(__file__).resolve().parent


@pytest.fixture(scope="session")
def database_settings() -> DatabaseSettings:
    """통합 테스트는 로컬의 kino_test에서만 돈다(개발 데이터와 원격 DB 보호)."""
    if os.environ.get("KINO_DB_NAME") != "kino_test":
        pytest.fail("통합 테스트는 ./kino db test로 실행하세요.", pytrace=False)
    settings = DatabaseSettings()
    require_local_target(settings)
    return settings


@pytest.fixture(scope="session")
def alembic_config(database_settings: DatabaseSettings) -> Config:
    return Config(toml_file=ROOT / "pyproject.toml")


@pytest.fixture(scope="session")
def migrated_database(alembic_config: Config, database_settings: DatabaseSettings):
    command.upgrade(alembic_config, "head")
    return database_settings


@pytest.fixture(scope="session")
def app_engine(migrated_database: DatabaseSettings) -> Iterator[Engine]:
    """API와 같은 제한 계정(kino_app)."""
    engine = create_db_engine(migrated_database.url)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def migrator_engine(migrated_database: DatabaseSettings) -> Iterator[Engine]:
    """테스트용 테이블을 준비하는 계정(kino_migrator). 업무 동작 검증에는 쓰지 않는다."""
    password = os.environ.get("KINO_DB_MIGRATOR_PASSWORD")
    if not password:
        pytest.fail(
            "KINO_DB_MIGRATOR_PASSWORD가 없어요. ./kino db test로 실행하세요.", pytrace=False
        )
    engine = create_db_engine(
        migrated_database.url.set(username="kino_migrator", password=password)
    )
    yield engine
    engine.dispose()


@pytest.fixture
def unit_of_work(app_engine: Engine) -> UnitOfWork:
    return UnitOfWork(create_session_factory(app_engine))
