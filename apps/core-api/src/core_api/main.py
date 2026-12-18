"""Core API 서버 조립. 업무 라우터는 각 기능 PR에서 create_app에 등록한다."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from restaurant.access.public import TokenVerifier
from restaurant.shared.db import (
    DatabaseSettings,
    UnitOfWork,
    create_db_engine,
    create_session_factory,
)

from core_api import access_errors, health


def create_app(
    settings: DatabaseSettings | None = None, token_verifier: TokenVerifier | None = None
) -> FastAPI:
    """설정이 없거나 잘못되면 서버가 뜨기 전에 실패한다.

    token_verifier가 없으면 인증이 필요한 요청은 모두 401이다. 환경변수로는 켜지지 않는다.
    로컬 개발 서버는 scripts/dev_api.py가 개발용 인증을 넘겨 만든다.
    """
    database = settings or DatabaseSettings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_db_engine(
            database.url, idle_in_transaction_seconds=database.idle_in_transaction_seconds
        )
        app.state.unit_of_work = UnitOfWork(create_session_factory(engine))
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="KINO Core API", lifespan=lifespan)
    app.state.token_verifier = token_verifier
    access_errors.install(app)
    app.include_router(health.router)
    return app
