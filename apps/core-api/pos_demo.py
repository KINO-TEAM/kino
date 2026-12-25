"""Standalone synthetic POS only. Never registered by the regular Core server."""

import logging
import os
import re
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from secrets import compare_digest
from time import monotonic as clock
from time import time as wall_clock
from uuid import UUID

import uvicorn
from core_api.dependencies import UnitOfWorkDep, get_store_access
from core_api.main import create_app
from fastapi import Request, Response
from fastapi.middleware.cors import CORSMiddleware
from restaurant.access.public import (
    AuthenticatedUser,
    Permission,
    Role,
    StoreAccess,
    StoreNotFoundError,
    UnauthenticatedError,
)
from restaurant.shared.db import DatabaseSettings, UnitOfWork, create_session_factory
from restaurant.shared.idempotency import InputHasher
from sqlalchemy import URL, create_engine, event

ORIGIN = "http://127.0.0.1:5197"
STORE = UUID(int=1)
OWNER = UUID(int=3)
ROOT = f"/v1/stores/{STORE}/"
DETAIL = re.compile(r"(?:orders|menu-items)/[0-9a-f-]{36}")
COMMON = {"orders", "menu-items", "menu-groups"}


class Session:
    def __init__(self, token):
        self._token = token.encode()
        lifetime = 8 * 3600
        self._expires = clock() + lifetime
        self._wall_expires = wall_clock() + lifetime
        self._expired = False

    def verify(self, token: str) -> AuthenticatedUser:
        # Sleep may pause monotonic time. A later clock correction cannot revive a session.
        if clock() >= self._expires or wall_clock() >= self._wall_expires:
            self._expired = True
        if self._expired or not compare_digest(token.encode(), self._token):
            raise UnauthenticatedError
        return AuthenticatedUser(id=OWNER)


class OwnerAccess(StoreAccess):
    @contextmanager
    def open(self, user, store_id, permission):
        if user.id != OWNER or store_id != STORE:
            raise StoreNotFoundError
        with super().open(user, store_id, permission) as context:
            if context.role != Role.OWNER:
                raise StoreNotFoundError
            yield context


def owner_access(unit_of_work: UnitOfWorkDep):
    return OwnerAccess(unit_of_work)


# Explicit regclass casts also fail closed if any expected table is missing.
CHECK = """
SELECT current_user = 'kino_app' AND session_user = current_user
 AND current_database() = 'postgres'
 AND NOT (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls)
 AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid)
 AND NOT EXISTS (SELECT FROM pg_database WHERE datname=current_database() AND datdba=r.oid)
 AND NOT has_database_privilege(current_database(), 'CREATE')
 AND NOT EXISTS (SELECT FROM pg_namespace WHERE nspowner=r.oid OR
   (nspname IN ('access','catalog','orders','shared') AND has_schema_privilege(oid,'CREATE')))
 AND NOT EXISTS (SELECT FROM pg_class WHERE relowner=r.oid)
 AND obj_description('access'::regnamespace, 'pg_namespace') = 'kino-synthetic-demo-42c716727c9d'
 AND (SELECT bool_and(row_security_active(t)) FROM unnest(ARRAY[
 'access.stores','access.memberships','access.users',
 'catalog.menu_items','catalog.menu_groups','catalog.option_groups','catalog.options',
 'catalog.menu_item_option_groups','orders.orders','orders.order_items',
 'orders.order_item_options','orders.order_adjustments','shared.audit_entries',
 'shared.outbox_events','shared.write_guards','shared.idempotency_records'
 ]::regclass[]) AS tables(t))
FROM pg_roles r WHERE rolname=current_user
"""


def verify_connection(connection, record):
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL search_path = pg_catalog")
        cursor.execute(CHECK)
        if cursor.fetchone() != (True,):
            raise RuntimeError("데모 DB 검증 실패")
        cursor.execute("SET TIME ZONE 'UTC'")
        cursor.execute("SET idle_in_transaction_session_timeout = '30s'")
    connection.commit()


def configuration(env):
    password, ca, token, key = (
        env.get("KINO_DEMO_" + name, "") for name in ("PASSWORD", "CA", "SESSION", "INPUT_SECRET")
    )
    if (
        not password.strip()
        or not Path(ca).is_absolute()
        or not Path(ca).is_file()
        or not re.fullmatch(r"[A-Za-z0-9_-]{32,}", token)
        or len(key.strip()) < 32
        or len({password, key, token}) != 3
    ):
        raise ValueError("데모 전용 설정을 확인하세요")
    url = URL.create(
        "postgresql+psycopg",
        username="kino_app.duadkbhffvlulynqzrlz",
        password=password,
        host="aws-0-ap-northeast-2.pooler.supabase.com",
        port=5432,
        database="postgres",
        query={"sslmode": "verify-full", "sslrootcert": ca, "gssencmode": "disable"},
    )
    return token, key.encode(), url


def build_app(token, key, url):
    session = Session(token)
    # Skip BaseSettings sources entirely. Only our replacement lifespan creates an engine.
    app = create_app(
        DatabaseSettings.model_construct(),
        session,
        input_hasher=InputHasher(active=1, keys={1: key}),
    )
    app.dependency_overrides[get_store_access] = owner_access

    @asynccontextmanager
    async def lifespan(app):
        engine = create_engine(
            url, hide_parameters=True, pool_pre_ping=True, connect_args={"connect_timeout": 5}
        )
        event.listen(engine, "connect", verify_connection)
        try:
            app.state.unit_of_work = UnitOfWork(create_session_factory(engine))
            with OwnerAccess(app.state.unit_of_work).open(
                session.verify(token), STORE, Permission.MENU_READ
            ):
                pass
            yield
        finally:
            engine.dispose()

    app.router.lifespan_context = lifespan

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        headers = request.headers
        if request.method != "OPTIONS":
            auth = headers.getlist("authorization")
            if len(auth) != 1 or not auth[0].startswith("Bearer "):
                return Response(status_code=401)
            try:
                session.verify(auth[0][7:])
            except UnauthenticatedError:
                return Response(status_code=401)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[ORIGIN],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Idempotency-Key", "Content-Type"],
        expose_headers=["Idempotent-Replayed"],
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        headers = request.headers
        if headers.getlist("host") != ["127.0.0.1:8197"] or headers.getlist("origin") not in (
            [],
            [ORIGIN],
        ):
            return Response(status_code=403)
        path = request.scope["path"]
        route = path.removeprefix(ROOT)
        method = request.method
        if method == "OPTIONS":
            method = headers.get("access-control-request-method")
        if not path.startswith(ROOT) or not (
            method == "GET"
            and (route in COMMON or DETAIL.fullmatch(route))
            or method == "POST"
            and route in COMMON | {"orders/quote"}
        ):
            return Response(status_code=404)
        return await call_next(request)

    return app


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    try:
        for name in list(os.environ):
            if name.startswith(("PG", "KINO_DB_", "UVICORN_")):
                del os.environ[name]
        app = build_app(*configuration(os.environ))
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=8197,
            workers=1,
            proxy_headers=False,
            access_log=False,
            log_config=None,
            ws="none",
        )
    except (Exception, SystemExit):
        raise SystemExit("데모 서버 실행 실패") from None
