from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from core_api.kitchen_channel import ChannelSettings, KitchenAccess, mount_kitchen_channel
from core_api.kitchen_signals import Grant
from fastapi import FastAPI
from fastapi.testclient import TestClient
from restaurant.workflows.subscription import Ticket
from starlette.websockets import WebSocketDisconnect

A, B, USER, DEVICE, ORDER, EVENT = (UUID(int=n) for n in range(1, 7))
ORIGIN = "https://kds.invalid"
PATH = f"/v1/stores/{A}/kitchen/7"
WS = f"wss://kds.invalid{PATH}"
START = datetime(2026, 1, 1, tzinfo=UTC)
ACCESS = KitchenAccess(Grant(A, USER, DEVICE, 7), START + timedelta(minutes=1))
SETTINGS = ChannelSettings(
    origin=ORIGIN, connections=2, per_store=1, queue_size=3, recheck_seconds=1, timeout_seconds=2
)


class Directory:
    now = START
    access = ACCESS
    row = Ticket(A, ORDER, 42, "pos", 1, "accepted")

    async def authenticate(self, connection):
        # Synthetic stand-in for the host's verified session.
        if connection.cookies.get("session") == "other":
            return replace(ACCESS, grant=replace(ACCESS.grant, store=B))
        if connection.cookies.get("session") == "current":
            return self.access
        return None

    async def read(self, grant):
        assert grant == ACCESS.grant
        return [self.row]


def test_disabled_does_not_register_even_with_valid_dependencies():
    app = FastAPI()
    directory = Directory()
    assert (
        mount_kitchen_channel(
            app, settings=SETTINGS, authenticate=directory.authenticate, read=directory.read
        )
        is None
    )
    assert mount_kitchen_channel(app, enabled=True) is None
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(PATH).status_code == 404


@pytest.fixture
def host():
    app = FastAPI()
    directory = Directory()
    feed = mount_kitchen_channel(
        app,
        enabled=True,
        settings=SETTINGS,
        authenticate=directory.authenticate,
        read=directory.read,
        now=lambda: directory.now,
    )
    with TestClient(
        app, base_url=ORIGIN, headers={"origin": ORIGIN, "cookie": "session=current"}
    ) as client:
        yield client, directory, feed


def test_path_is_a_constraint_and_never_a_grant(host):
    client, directory, feed = host
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(WS.replace(str(A), str(B))):
        pytest.fail("cross-store connection")
    assert client.get(PATH[:-1] + "8").status_code == 403
    assert client.get(PATH.replace(str(A), str(B))).status_code == 403
    assert not feed.clients
    directory.row = replace(directory.row, store=B)
    response = client.get(PATH)
    assert response.status_code == 403
    assert str(ORDER) not in response.text


@pytest.mark.parametrize(
    "url,headers",
    [
        (WS.replace("wss:", "ws:"), {}),
        (WS, {"origin": "https://kds.invalid.evil.invalid"}),
        (WS, {"cookie": "session=missing"}),
        (WS + "?store=A", {}),
    ],
)
def test_reject_before_subscribing(host, url, headers):
    client, _, feed = host
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(url, headers=headers):
        pytest.fail("unsafe handshake")
    assert not feed.clients


def test_store_budget_and_post_commit_source_are_independent(host):
    client, _, feed = host
    with client.websocket_connect(WS) as first:
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(WS):
            pytest.fail("store budget")
        with client.websocket_connect(
            WS.replace(str(A), str(B)), headers={"cookie": "session=other"}
        ) as other:
            for store, version in ((B, 9), (A, 2)):
                client.portal.call(feed.committed, store, ORDER, version, EVENT, START)
            assert first.receive_json()["payload"]["version"] == 2
            assert other.receive_json()["payload"]["version"] == 9
            assert client.get(PATH).headers["cache-control"] == "no-store"
    assert not feed.clients
    with client.websocket_connect(WS):
        assert len(feed.clients) == 1


@pytest.mark.parametrize("end", ["logout", "expired", "device"])
def test_no_queued_signal_after_loss_of_access(host, end):
    client, directory, feed = host
    with client.websocket_connect(WS) as socket:
        if end == "logout":
            directory.access = None
        elif end == "expired":
            directory.now = ACCESS.expires_at
        else:
            directory.access = replace(ACCESS, grant=replace(ACCESS.grant, device=EVENT))
        client.portal.call(feed.committed, A, ORDER, 2, EVENT, START)
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 1008
    assert not feed.clients


def test_recheck_after_complete_http_read_and_allow_browser_same_origin_get():
    directory = Directory()
    app = FastAPI()

    async def read(grant):
        rows = await directory.read(grant)
        directory.access = None
        return rows

    mount_kitchen_channel(
        app,
        enabled=True,
        settings=SETTINGS,
        authenticate=directory.authenticate,
        read=read,
        now=lambda: START,
    )
    with TestClient(app, base_url=ORIGIN, headers={"cookie": "session=current"}) as client:
        assert client.get(PATH).status_code == 403
        assert client.get(PATH, headers={"sec-fetch-site": "same-origin"}).status_code == 403
        assert directory.access is None


@pytest.mark.parametrize(
    "change",
    [
        {"origin": "http://kds.invalid"},
        {"origin": "https://kds.invalid/path"},
        {"origin": "https://user@kds.invalid"},
        {"connections": 0},
        {"per_store": False},
        {"queue_size": -1},
        {"recheck_seconds": float("nan")},
        {"timeout_seconds": 0},
    ],
)
def test_invalid_transport_settings_cannot_enable_a_route(change):
    with pytest.raises(ValueError):
        replace(SETTINGS, **change)


def test_authorization_failure_during_idle_recheck_closes_without_waiting_for_events():
    app = FastAPI()
    directory = Directory()

    async def once(conn):
        access = await directory.authenticate(conn)
        directory.access = None
        return access

    feed = mount_kitchen_channel(
        app,
        enabled=True,
        settings=replace(SETTINGS, recheck_seconds=0.01),
        authenticate=once,
        read=directory.read,
        now=lambda: START,
    )
    with TestClient(
        app, base_url=ORIGIN, headers={"origin": ORIGIN, "cookie": "session=current"}
    ) as client:
        with client.websocket_connect(WS) as socket:
            with pytest.raises(WebSocketDisconnect) as exc:
                socket.receive_json()
            assert exc.value.code == 1008
        assert not feed.clients


def test_directory_outage_is_retryable_and_renewed_grant_keeps_access():
    app = FastAPI()
    healthy = False
    count = 0

    async def verify(_):
        nonlocal count
        count += 1
        if not healthy:
            raise TimeoutError
        return replace(ACCESS, expires_at=ACCESS.expires_at + timedelta(seconds=count))

    feed = mount_kitchen_channel(
        app,
        enabled=True,
        settings=replace(SETTINGS, recheck_seconds=0.03),
        authenticate=verify,
        read=Directory().read,
        now=lambda: START,
    )
    with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as client:
        assert client.get(PATH).status_code == 503
        with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect(WS):
            pass
        assert exc.value.code == 1013
        healthy = True
        assert client.get(PATH).status_code == 200
        with client.websocket_connect(WS) as socket:
            healthy = False
            with pytest.raises(WebSocketDisconnect) as exc:
                socket.receive_json()
            assert exc.value.code == 1013
        assert not feed.clients
