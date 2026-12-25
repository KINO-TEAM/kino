from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

TOKEN = "abcdefghijklmnopqrstuvwxyz0123456789"
ROOT = f"/v1/stores/{UUID(int=1)}"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1]))
    import pos_demo

    return pos_demo


@pytest.fixture
def client(demo):
    # No lifespan or sockets. Read endpoints would fail if a denied request reached Core.
    return TestClient(demo.build_app(TOKEN, b"x" * 32, None), base_url="http://127.0.0.1:8197")


def test_only_store_a_and_expected_host_origin(client):
    path = ROOT + "/orders"
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get(path.replace("001/", "002/"), headers=AUTH).status_code == 404
    assert client.get(path, headers={**AUTH, "Host": "localhost"}).status_code == 403
    assert client.get(path, headers={**AUTH, "Origin": "null"}).status_code == 403
    assert client.get("/docs", headers=AUTH).status_code == 404
    assert client.post(ROOT + "/option-groups", headers=AUTH).status_code == 404


def test_session_expiry(demo, monkeypatch):
    monkeypatch.setattr(demo, "clock", lambda: 0)
    session = demo.Session(TOKEN)
    assert session.verify(TOKEN).id == UUID(int=3)
    monkeypatch.setattr(demo, "clock", lambda: 28800)
    with pytest.raises(demo.UnauthenticatedError):
        session.verify(TOKEN)


def test_preflight_and_sanitized_validation(client, demo):
    path = ROOT + "/orders"
    headers = {
        "Origin": demo.ORIGIN,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,idempotency-key,content-type",
    }
    response = client.options(path, headers=headers)
    assert response.headers["access-control-allow-origin"] == demo.ORIGIN
    response = client.post(
        path,
        headers={**AUTH, "Origin": demo.ORIGIN, "Content-Type": "application/json"},
        content="{private",
    )
    assert response.status_code == 422
    assert "private" not in response.text
    assert response.headers["access-control-expose-headers"] == "Idempotent-Replayed"


def test_fixed_target_and_independent_secrets(demo):
    env = dict(
        KINO_DEMO_CA=__file__,
        KINO_DEMO_PASSWORD="fixture",
        KINO_DEMO_SESSION=TOKEN,
        KINO_DEMO_INPUT_SECRET="x" * 32,
        PGHOST="invalid",
        KINO_DB_HOST="invalid",
    )
    _, _, url = demo.configuration(env)
    assert (url.host, url.port, url.database, url.username) == (
        "aws-0-ap-northeast-2.pooler.supabase.com",
        5432,
        "postgres",
        "kino_app.duadkbhffvlulynqzrlz",
    )
    assert dict(url.query) == dict(
        sslmode="verify-full", sslrootcert=__file__, gssencmode="disable"
    )
    for name, value in (
        ("SESSION", TOKEN[:31]),
        ("SESSION", TOKEN + "한"),
        ("SESSION", TOKEN + "."),
        ("CA", "relative"),
        ("INPUT_SECRET", TOKEN),
        ("INPUT_SECRET", "short"),
        ("PASSWORD", ""),
    ):
        with pytest.raises(ValueError) as error:
            demo.configuration({**env, "KINO_DEMO_" + name: value})
        assert TOKEN not in str(error.value)


def test_reconnection_rechecks_guard(demo):
    from unittest.mock import MagicMock

    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [(True,), (False,), (None,), None]
    demo.verify_connection(connection, None)
    for _ in range(3):
        with pytest.raises(RuntimeError):
            demo.verify_connection(connection, None)
    assert connection.commit.call_count == 1


def test_staff_downgrade_blocks_same_transaction(demo, monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    monkeypatch.setattr(
        demo.StoreAccess, "open", lambda *args: nullcontext(SimpleNamespace(role=demo.Role.STAFF))
    )
    with (
        pytest.raises(demo.StoreNotFoundError),
        demo.OwnerAccess(None).open(
            demo.AuthenticatedUser(id=demo.OWNER), demo.STORE, demo.Permission.ORDER_READ
        ),
    ):
        pytest.fail("staff reached demo")


def test_authenticated_detail_uses_core_with_owner_scope(client, demo, monkeypatch):
    from core_api.rest import orders

    seen = []
    client.app.state.unit_of_work = object()

    class Reader:
        def __init__(self, access, user, store_id):
            seen.append((type(access), user.id, store_id))

        def detail(self, order_id):
            return None

    monkeypatch.setattr(orders, "OrderReader", Reader)
    response = client.get(ROOT + f"/orders/{UUID(int=4)}", headers=AUTH)
    assert seen == [(demo.OwnerAccess, UUID(int=3), UUID(int=1))]
    assert response.json()["code"] == "ORDER_NOT_FOUND"


def test_session_expires_during_sleep_even_if_monotonic_pauses(demo, monkeypatch):
    monkeypatch.setattr(demo, "clock", lambda: 1)
    monkeypatch.setattr(demo, "wall_clock", lambda: 100, raising=False)
    session = demo.Session(TOKEN)
    monkeypatch.setattr(demo, "wall_clock", lambda: 100 + 28800, raising=False)
    with pytest.raises(demo.UnauthenticatedError):
        session.verify(TOKEN)
    monkeypatch.setattr(demo, "wall_clock", lambda: 200, raising=False)
    with pytest.raises(demo.UnauthenticatedError):
        session.verify(TOKEN)
