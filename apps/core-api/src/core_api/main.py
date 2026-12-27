"""Core API 서버 조립. 업무 라우터는 각 기능 PR에서 create_app에 등록한다."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from restaurant.access.public import DevTokens, TokenVerifier
from restaurant.catalog.public import CatalogPolicy
from restaurant.shared.db import (
    DatabaseSettings,
    UnitOfWork,
    create_db_engine,
    create_session_factory,
)
from restaurant.shared.idempotency import InputHasher

from core_api import access_errors, health
from core_api.rest import catalog, orders


def create_app(
    settings: DatabaseSettings | None = None,
    token_verifier: TokenVerifier | None = None,
    *,
    input_hasher: InputHasher | None = None,
    order_recovery: bool = False,
    catalog_policy: CatalogPolicy | None = None,
) -> FastAPI:
    """설정이 없거나 잘못되면 서버가 뜨기 전에 실패한다.

    token_verifier가 없으면 인증이 필요한 요청은 모두 401이다. 환경변수로는 켜지지 않는다.
    로컬 개발 서버는 scripts/dev_api.py가 개발용 인증을 넘겨 만든다.
    """
    app = _base_app(settings or DatabaseSettings(), token_verifier, input_hasher)
    app.include_router(catalog.router)
    if catalog_policy is not None:
        from core_api.rest.catalog_changes import create_catalog_changes_router

        app.include_router(create_catalog_changes_router(catalog_policy))
    if order_recovery is True:
        app.include_router(orders.recovery_router)
    app.include_router(orders.router)
    return app


def _base_app(
    database: DatabaseSettings,
    token_verifier: TokenVerifier | None,
    input_hasher: InputHasher | None,
) -> FastAPI:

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
    app.state.input_hasher = input_hasher
    access_errors.install(app)
    app.include_router(health.router)
    return app


def create_preview_app(settings: DatabaseSettings, tokens: DevTokens) -> FastAPI:
    """Opt-in factory for isolated synthetic verification only."""
    from core_api.rest import closing

    if (
        settings.host != "127.0.0.1"
        or settings.name not in {"kino_dev", "kino_test"}
        or not isinstance(tokens, DevTokens)
    ):
        raise ValueError("Local synthetic database and development tokens required")
    app = _base_app(settings, tokens, None)
    app.include_router(closing.router)
    return app
