from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from core_api.kitchen_signals import Feed, Grant, rehearsal
from fastapi.testclient import TestClient
from restaurant.workflows.subscription import Ticket
from starlette.websockets import WebSocketDisconnect

A, B, USER, DEVICE, ORDER = (uuid4() for _ in range(5))
ORIGIN = "https://practice.invalid"
HEADERS = {"origin": ORIGIN, "authorization": "Bearer session-a"}
PATH = "/practice/kitchen"
URL = "wss://testserver" + PATH


@pytest.fixture
def host():
    permits = {"session-a": Grant(A, USER, DEVICE, 1), "session-b": Grant(B, USER, DEVICE, 1)}
    tickets = {A: [Ticket(A, ORDER, 1, "demo", 1, "waiting")], B: []}
    feed = Feed(2)
    app = rehearsal(feed, ORIGIN, permits.get, lambda grant: tickets[grant.store])
    with TestClient(app, base_url="https://testserver") as client:
        yield client, feed, permits, tickets


def test_only_tls_origin_and_live_grants(host):
    client, feed, permits, tickets = host
    for url, headers in [
        ("ws://testserver" + PATH, HEADERS),
        (URL + "?x=y", HEADERS),
        (URL, {}),
        (URL, dict(HEADERS, origin="https://fake.invalid")),
        (URL, dict(HEADERS, authorization="Bearer unknown")),
    ]:
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(url, headers=headers):
            pytest.fail("unauthorized connection")
    assert not feed.clients
    assert client.get(PATH).status_code == 403
    tickets[A] = [Ticket(B, ORDER, 2, "demo", 1, "waiting")]
    assert client.get(PATH, headers=HEADERS).status_code == 403


def test_subscribe_before_read_isolates_hints_and_rechecks_session(host):
    client, feed, permits, tickets = host

    def publish(store, version):
        return client.portal.call(feed.committed, store, ORDER, version, uuid4(), datetime.now(UTC))

    with client.websocket_connect(URL, headers=HEADERS) as sock:
        assert client.get(PATH, headers=HEADERS).json()[0]["version"] == 1
        publish(B, 99)
        tickets[A][0] = replace(tickets[A][0], version=2, status="baking")
        publish(A, 2)
        frame = sock.receive_json()
        assert frame["type"] == "kitchen.changed"
        payload = frame["payload"]
        assert set(payload) == {"event_id", "entity_id", "occurred_at", "version"}
        assert (payload["entity_id"], payload["version"]) == (str(ORDER), 2)
        assert client.get(PATH, headers=HEADERS).json()[0]["status"] == "baking"
        permits["session-a"] = replace(permits["session-a"], epoch=2)
        publish(A, 3)
        with pytest.raises(WebSocketDisconnect):
            sock.receive_json()
    assert not feed.clients
    tickets[A][0] = replace(tickets[A][0], version=4, status="done")
    publish(A, 4)
    with client.websocket_connect(URL, headers=HEADERS):
        assert client.get(PATH, headers=HEADERS).json()[0]["version"] == 4
    assert not feed.clients


def test_no_socket_command_or_foreign_subscription(host):
    client, feed, _, tickets = host
    with client.websocket_connect(URL, headers=HEADERS) as sock:
        sock.send_json({"store": str(B), "operation": "complete"})
        with pytest.raises(WebSocketDisconnect):
            sock.receive_json()
    assert tickets[A][0].status == "waiting"


def test_connection_limit_and_overflow_force_resync(host):
    client, feed, _, _ = host

    async def burst():
        for version in range(1, 35):
            await feed.committed(A, ORDER, version, uuid4(), datetime.now(UTC))

    with (
        client.websocket_connect(URL, headers=HEADERS) as first,
        client.websocket_connect(URL, headers=HEADERS) as second,
    ):
        with pytest.raises(WebSocketDisconnect), client.websocket_connect(URL, headers=HEADERS):
            pytest.fail("capacity")
        client.portal.call(burst)
        for sock in (first, second):
            with pytest.raises(WebSocketDisconnect) as exc:
                sock.receive_json()
            assert exc.value.code == 1013
    assert not feed.clients
