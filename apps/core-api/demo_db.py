"""신규 전용 DB의 합성 시연. 서버를 열거나 관리자 연결을 받지 않는다."""

import os
import re
import secrets
import sys
from io import StringIO
from pathlib import Path
from uuid import UUID, uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from core_api.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr
from restaurant.access.public import AuthenticatedUser, UnauthenticatedError
from restaurant.shared.db import DatabaseSettings, create_db_engine
from restaurant.shared.idempotency import InputHasher
from sqlalchemy import URL, text

A, B, OWNER, OTHER = (UUID(int=i) for i in range(1, 5))


def bootstrap() -> str:
    scripts = ScriptDirectory(str(Path(__file__).resolve().parents[2] / "migrations"))
    if scripts.get_current_head() != "42c716727c9d":
        raise ValueError("새 revision의 권한 검토 필요")
    sql = StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": sql}
    )
    # 첫 revision의 public 전체 ACL 변경은 전용 로컬 개발 DB에서만 허용한다.
    with Operations.context(context):
        for revision in reversed(list(scripts.iterate_revisions("head", "6ef67926d6ac"))):
            revision.module.upgrade()
    return f"""BEGIN;
SET LOCAL search_path = pg_catalog, public;
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_class WHERE relnamespace = 'public'::regnamespace)
     OR EXISTS (SELECT FROM pg_type WHERE typnamespace = 'public'::regnamespace)
     OR EXISTS (SELECT FROM pg_proc WHERE pronamespace = 'public'::regnamespace)
     OR EXISTS (SELECT FROM pg_namespace WHERE nspname IN ('access','shared','catalog','orders'))
  THEN RAISE EXCEPTION 'requires empty demo database'; END IF;
END $$;
CREATE ROLE kino_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
GRANT USAGE ON SCHEMA public TO kino_app;
{sql.getvalue()}
COMMENT ON SCHEMA access IS 'kino-synthetic-demo-42c716727c9d';
REVOKE EXECUTE ON FUNCTION shared.require_closed_write() FROM PUBLIC;
DO $$
DECLARE api name;
BEGIN
  IF has_schema_privilege('kino_app','public','CREATE') THEN
    RAISE EXCEPTION 'unsafe public permissions';
  END IF;
  FOR api IN SELECT rolname FROM pg_roles
             WHERE rolname IN ('anon','authenticated','service_role') LOOP
    EXECUTE format('REVOKE EXECUTE ON FUNCTION public.current_store_id(),
                    public.current_user_id() FROM %I', api);
    IF has_function_privilege(api,'public.current_store_id()','EXECUTE')
       OR has_function_privilege(api,'public.current_user_id()','EXECUTE')
    THEN RAISE EXCEPTION 'unsafe function permissions'; END IF;
  END LOOP;
END $$;
INSERT INTO access.stores(id,name,created_at)
VALUES ('{A}','Demo A',now()), ('{B}','Demo B',now());
INSERT INTO access.users(id,display_name,created_at)
VALUES ('{OWNER}','Demo A',now()), ('{OTHER}','Demo B',now());
INSERT INTO access.memberships(store_id,user_id,role,created_at)
VALUES ('{A}','{OWNER}','owner',now()), ('{B}','{OTHER}','owner',now());
COMMIT;"""


class Remote(DatabaseSettings):
    ca: str

    @property
    def url(self) -> URL:
        return super().url.update_query_dict(
            {"sslmode": "verify-full", "sslrootcert": self.ca, "gssencmode": "disable"}
        )


def settings(mode: str, env: dict[str, str]) -> DatabaseSettings:
    if any(key.startswith(("PG", "KINO_DB_")) or key == "KINO_ENV" for key in env):
        raise ValueError("격리된 환경 필요")
    password = env.get("KINO_DEMO_PASSWORD")
    if not password:
        raise ValueError("앱 암호 필요")
    common = dict(_env_file=None, app_user="kino_app", app_password=SecretStr(password))
    host, ca = env.get("KINO_DEMO_HOST"), env.get("KINO_DEMO_CA")
    if mode == "local" and host is None and ca is None:
        return DatabaseSettings(**common, host="127.0.0.1", port=55439, name="kino_demo")
    if mode == "remote" and re.fullmatch(r"db\.[a-z0-9]{20}\.supabase\.co", host or ""):
        if ca and Path(ca).is_absolute():
            return Remote(**common, host=host, port=5432, name="postgres", ca=ca)
    raise ValueError("데모 대상 오류")


def require(ok: bool) -> None:
    if not ok:
        raise ValueError("데모 검증 실패")


def run(db: DatabaseSettings) -> None:
    with create_db_engine(db.url).connect() as conn:
        require(
            conn.scalar(
                text("""
            SELECT current_user = 'kino_app' AND session_user = current_user
              AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication)
              AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid)
              AND NOT has_schema_privilege('public','CREATE')
              AND obj_description('access'::regnamespace, 'pg_namespace')
                  = 'kino-synthetic-demo-42c716727c9d'
              AND row_security_active('orders.orders')
              AND row_security_active('catalog.menu_items')
              AND row_security_active('access.stores')
            FROM pg_roles r WHERE rolname = current_user
        """)
            )
        )
        require(not conn.scalar(text("SELECT EXISTS (SELECT FROM access.stores)")))
        conn.execute(text("SELECT set_config('kino.store_id', :id, true)"), {"id": str(A)})
        require(conn.scalars(text("SELECT id FROM access.stores")).all() == [A])

    tokens = {secrets.token_hex(): OWNER, secrets.token_hex(): OTHER}
    first, second = tokens

    class Synthetic:
        def verify(self, token: str) -> AuthenticatedUser:
            if token not in tokens:
                raise UnauthenticatedError
            return AuthenticatedUser(tokens[token])

    hasher = InputHasher(1, {1: secrets.token_bytes(32)})

    def client() -> TestClient:
        return TestClient(create_app(db, token_verifier=Synthetic(), input_hasher=hasher))

    root = f"/v1/stores/{A}"
    orders = root + "/orders"
    price = {"amount": 12000, "currency": "KRW"}
    with client() as api:
        api.headers["Authorization"] = "Bearer " + first
        menu = api.post(
            root + "/menu-items",
            headers={"Idempotency-Key": str(uuid4())},
            json={"name": "합성 피자", "price": price},
        )
        require(menu.status_code == 201)
        body = {"items": [{"menu_item_id": menu.json()["id"], "quantity": 1}]}
        placed = api.post(orders, headers={"Idempotency-Key": str(uuid4())}, json=body)
        require(placed.status_code == 201)
        saved = placed.json()
        require(saved["total"] == price)
    with client() as api:
        api.headers["Authorization"] = "Bearer " + first
        path = orders + "/" + saved["id"]
        detail = api.get(path)
        require(detail.status_code == 200 and detail.json()["id"] == saved["id"])
        require(
            detail.json()["total"] == price and detail.json()["items"][0]["name"] == "합성 피자"
        )
        api.headers["Authorization"] = "Bearer " + second
        require(api.get(path).status_code == 404)
        other = f"/v1/stores/{B}/orders"
        require(api.get(other + "/" + saved["id"]).status_code == 404)
        denied = api.post(other, headers={"Idempotency-Key": str(uuid4())}, json=body)
        require(denied.status_code == 422 and denied.json()["code"] == "MENU_ITEM_NOT_FOUND")


if __name__ == "__main__":
    if sys.argv[1:] == ["sql"]:
        print(bootstrap())
    elif sys.argv[1:] in (["local"], ["remote"]):
        try:
            run(settings(sys.argv[1], dict(os.environ)))
        except Exception:
            sys.exit("데모 실패. 대상·인증서·권한·합성 데이터 확인 필요")
        print("OK: 메뉴 등록, 주문 저장, 재접속 조회, 매장 간 접근 거부")
    else:
        sys.exit("demo_db.py sql | local | remote")
