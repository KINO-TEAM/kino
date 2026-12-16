"""Core API 서버 조립. 업무 라우터는 각 기능 PR에서 create_app에 등록한다."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from restaurant.shared.db import (
    DatabaseSettings,
    UnitOfWork,
    create_db_engine,
    create_session_factory,
)

from core_api import health


def create_app(settings: DatabaseSettings | None = None) -> FastAPI:
    """설정이 없거나 잘못되면 서버가 뜨기 전에 실패한다."""
    database = settings or DatabaseSettings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_db_engine(database.url)
        app.state.unit_of_work = UnitOfWork(create_session_factory(engine))
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="KINO Core API", lifespan=lifespan)
    app.include_router(health.router)
    return app
