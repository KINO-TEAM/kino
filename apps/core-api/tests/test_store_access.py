"""인증·매장·역할 오류의 HTTP 응답. 역할별 거부 응답을 테스트용 라우터에서 확인한다."""

from datetime import timedelta
from uuid import UUID, uuid4

import jwt
import pytest
from core_api.dependencies import CurrentUserDep, StoreAccessDep
from core_api.main import create_app
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from restaurant.access.public import DevTokens, Permission
from restaurant.shared.db import DatabaseSettings, SettingsError
from restaurant.shared.db.local_only import NotLocalDatabaseError
from sqlalchemy import text

SECRET = "s" * 40
TOKENS = DevTokens(SecretStr(SECRET))


def client_for(settings: DatabaseSettings, tokens: DevTokens | None = TOKENS) -> TestClient:
    return with_probe(create_app(settings, token_verifier=tokens))


def with_probe(app: FastAPI) -> TestClient:
    @app.get("/v1/stores/{store_id}/probe")
    def read(store_id: UUID, user: CurrentUserDep, access: StoreAccessDep):
        with access.open(user, store_id, Permission.MENU_READ) as store:
            return {"role": store.role, "store_id": store.store_id}

    @app.post("/v1/stores/{store_id}/probe")
    def write(store_id: UUID, user: CurrentUserDep, access: StoreAccessDep):
        with access.open(user, store_id, Permission.MENU_WRITE) as store:
            return {"role": store.role}

    return TestClient(app)


def bearer(user_id: UUID, **options) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS.issue(user_id, **options)}"}


def bearer_expiring(exp: object) -> dict[str, str]:
    claims = {"sub": str(uuid4()), "iss": "kino-dev", "aud": "kino-core-api", "exp": exp}
    return {"Authorization": f"Bearer {jwt.encode(claims, SECRET, 'HS256')}"}


def assert_problem(response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert (body["status"], body["code"]) == (status, code)
    assert {"type", "title", "detail"} <= set(body)
    assert body["correlation_id"] == response.headers["x-correlation-id"]


def unreachable() -> DatabaseSettings:
    return DatabaseSettings(host="127.0.0.1", port=1, app_password="unused")


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer dev-mock-token"},
        {"Authorization": "Basic YTpi"},
        bearer(uuid4(), valid_for=timedelta(seconds=-1)),
        bearer_expiring(float("inf")),
        bearer_expiring(float("nan")),
        bearer_expiring("9999999999"),
        bearer_expiring(True),
    ],
    ids=["missing", "unknown", "basic", "expired", "inf", "nan", "text", "bool"],
)
def test_unauthenticated_request_stops_before_the_database(headers):
    with client_for(unreachable()) as client:
        response = client.get(f"/v1/stores/{uuid4()}/probe", headers=headers)
    assert_problem(response, 401, "UNAUTHENTICATED")
    assert response.headers["www-authenticate"] == "Bearer"


def test_every_token_is_refused_outside_development(monkeypatch):
    monkeypatch.delenv("KINO_ENV", raising=False)
    monkeypatch.setenv("KINO_DEV_AUTH_SECRET", SECRET)
    with client_for(unreachable(), tokens=None) as client:
        response = client.get(f"/v1/stores/{uuid4()}/probe", headers=bearer(uuid4()))
    assert_problem(response, 401, "UNAUTHENTICATED")


def local_development(monkeypatch, **changes: str) -> None:
    """VS Code가 .env를 터미널에 넣은 것처럼 개발용 인증 값이 모두 환경변수에 있다."""
    values = {
        "KINO_ENV": "development",
        "KINO_DEV_AUTH_SECRET": SECRET,
        "KINO_DEV_INPUT_SECRET": "x" * 40,
        "KINO_DB_HOST": "127.0.0.1",
        "KINO_DB_PORT": "1",
        "KINO_DB_APP_PASSWORD": "unused",
    }
    for name, value in (values | changes).items():
        monkeypatch.setenv(name, value)


def test_environment_variables_cannot_turn_dev_auth_on_in_the_normal_server(monkeypatch):
    local_development(monkeypatch)
    with with_probe(create_app()) as client:
        response = client.get(f"/v1/stores/{uuid4()}/probe", headers=bearer(uuid4()))
    assert_problem(response, 401, "UNAUTHENTICATED")


def test_only_the_development_server_accepts_dev_tokens(monkeypatch):
    from scripts.dev_api import create_dev_app

    local_development(monkeypatch)
    app = create_dev_app()

    @app.get("/probe")
    def me(user: CurrentUserDep):
        return user.id

    user_id = uuid4()
    with TestClient(app) as client:
        assert client.get("/probe", headers=bearer(user_id)).json() == str(user_id)
        assert_problem(client.get("/probe"), 401, "UNAUTHENTICATED")


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"KINO_DEV_INPUT_SECRET": SECRET}, SettingsError),
        ({"KINO_DEV_INPUT_SECRET": "short"}, SettingsError),
        ({"KINO_ENV": ""}, SettingsError),
        ({"KINO_ENV": "production"}, SettingsError),
        ({"KINO_DEV_AUTH_SECRET": "short"}, SettingsError),
        ({"KINO_DB_HOST": "db.example.com"}, NotLocalDatabaseError),
    ],
)
def test_the_development_server_does_not_start_elsewhere(monkeypatch, changes, error):
    from scripts.dev_api import create_dev_app

    local_development(monkeypatch, **changes)
    with pytest.raises(error):
        create_dev_app()


@pytest.mark.integration
def test_member_reaches_only_their_store_and_role(migrated_database, members):
    with client_for(migrated_database) as client:
        path = f"/v1/stores/{members['store']}/probe"
        staff, owner = bearer(members["staff"]), bearer(members["owner"])
        assert client.get(path, headers=staff).json() == {
            "role": "staff",
            "store_id": str(members["store"]),
        }
        assert client.post(path, headers=owner).status_code == 200
        assert_problem(client.post(path, headers=staff), 403, "FORBIDDEN")
        others = [
            client.get(f"/v1/stores/{store}/probe", headers=owner)
            for store in (members["other"], uuid4())
        ]
    for response in others:
        assert_problem(response, 404, "STORE_NOT_FOUND")
    first, second = (response.json() for response in others)
    assert first.pop("correlation_id") != second.pop("correlation_id")
    assert first == second


@pytest.mark.integration
def test_one_token_gets_each_stores_own_role(migrated_database, members):
    headers = bearer(members["both"])
    owned, staffed = (f"/v1/stores/{members[name]}/probe" for name in ("store", "other"))
    with client_for(migrated_database) as client:
        for _ in range(2):
            assert client.post(owned, headers=headers).json() == {"role": "owner"}
            assert client.get(staffed, headers=headers).json()["role"] == "staff"
            assert_problem(client.post(staffed, headers=headers), 403, "FORBIDDEN")


@pytest.mark.integration
def test_membership_changes_apply_to_the_next_request_with_the_same_token(
    migrated_database, members, migrator_engine
):
    path, headers = f"/v1/stores/{members['store']}/probe", bearer(members["owner"])
    who = {"u": members["owner"]}
    with client_for(migrated_database) as client:
        assert client.post(path, headers=headers).status_code == 200
        with migrator_engine.begin() as connection:
            connection.execute(
                text("UPDATE access.memberships SET role = 'staff' WHERE user_id = :u"), who
            )
        assert_problem(client.post(path, headers=headers), 403, "FORBIDDEN")
        with migrator_engine.begin() as connection:
            connection.execute(text("DELETE FROM access.memberships WHERE user_id = :u"), who)
        assert_problem(client.get(path, headers=headers), 404, "STORE_NOT_FOUND")
        assert_problem(client.post(path, headers=headers), 404, "STORE_NOT_FOUND")
