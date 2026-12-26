"""The recovery route has the same authentication and input as order creation."""

from uuid import UUID

import pytest
from core_api.dependencies import get_store_access
from core_api.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr
from restaurant.access.public import DevTokens, Permission, PermissionDeniedError
from restaurant.shared.db import DatabaseSettings
from restaurant.shared.idempotency import (
    ExpiredKey,
    InProgress,
    InputHasher,
    KeyReused,
    ResultUnavailable,
)
from restaurant.workflows.public import OrderService

STORE, USER, MENU = (UUID(int=n) for n in range(1, 4))
PATH = f"/v1/stores/{STORE}/orders/recover"
BODY = {"items": [{"menu_item_id": str(MENU), "quantity": 1}]}
KEY = "synthetic-recovery-marker"
HEADER = {"Idempotency-Key": KEY}
TOKENS = DevTokens(SecretStr("t" * 40))
HASHER = InputHasher(1, {1: bytes(range(32))})


class Denied:
    def open(self, user, store_id, permission):
        assert (user.id, store_id, permission) == (USER, STORE, Permission.ORDER_READ)
        raise PermissionDeniedError


@pytest.fixture
def client():
    settings = DatabaseSettings(_env_file=None, host="127.0.0.1", port=1, app_password="unused")
    app = create_app(settings, TOKENS, input_hasher=HASHER, order_recovery=True)
    app.dependency_overrides[get_store_access] = Denied
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + TOKENS.issue(USER)
        yield client


def test_recovery_requires_authentication_and_current_order_read_access(client):
    assert client.post(PATH, headers=HEADER, json=BODY).status_code == 403
    del client.headers["Authorization"]
    denied = client.post(PATH, headers=HEADER, json=BODY)
    assert denied.status_code == 401
    assert denied.headers["WWW-Authenticate"] == "Bearer"


def test_recovery_requires_exactly_one_header_and_no_query_or_body_key(client):
    for headers in ({}, [("Idempotency-Key", KEY)] * 2, {"Idempotency-Key": " " * 3}):
        bad = client.post(PATH, headers=headers, json=BODY)
        assert (bad.status_code, bad.json()["code"]) == (400, "IDEMPOTENCY_KEY_REQUIRED")
    assert client.post(PATH + "?key=ignored", json=BODY).status_code == 400
    assert client.post(PATH + "?key=ignored", json=BODY, headers=HEADER).status_code == 400
    bad = client.post(PATH, json=dict(BODY, idempotency_key=KEY), headers=HEADER)
    assert bad.status_code == 422 and KEY not in bad.text


@pytest.mark.parametrize(
    ("failure", "status"),
    [(ExpiredKey, 409), (ResultUnavailable, 409), (InProgress, 409), (KeyReused, 422)],
)
def test_recovery_preserves_create_input_and_never_echoes_errors(
    client, monkeypatch, caplog, failure, status
):
    def recover(self, data, *, key, hasher, correlation_id):
        assert (self.user.id, self.store_id) == (USER, STORE)
        assert (data, key, hasher) == (BODY, KEY, HASHER)
        assert isinstance(correlation_id, UUID)
        raise failure(KEY)

    monkeypatch.setattr(OrderService, "recover", recover)
    result = client.post(PATH, headers=HEADER, json=BODY)
    assert (result.status_code, result.json()["code"]) == (status, failure.code)
    assert KEY not in result.text and KEY not in caplog.text
    assert "재접수" not in result.text


@pytest.fixture
def accepted(monkeypatch):
    amount = {"currency": "KRW", "amount": 12500}
    line = dict(
        BODY["items"][0],
        id=str(UUID(int=4)),
        name="콤비",
        selected_options=[],
        unit_price=amount,
        line_total=amount,
    )
    detail = dict(
        id=str(UUID(int=5)),
        order_no=1,
        version=1,
        status="accepted",
        channel="pos",
        ordered_at="2026-12-20T13:00:00Z",
        business_date="2026-12-20",
        created_by=dict(actor_type="user", actor_id=str(USER)),
        fulfillment_type="takeout",
        payment_status="unpaid",
        payment_method=None,
        paid_at=None,
        table_label=None,
        customer_id=None,
        contact=None,
        utensils_needed=False,
        store_request=None,
        rider_request=None,
        memo=None,
        items=[line],
        items_total=amount,
        adjustments=[],
        total=amount,
    )
    monkeypatch.setattr(OrderService, "recover", lambda *a, **kw: detail)
    return detail


def test_recovered_order_uses_detail_contract_without_replaying_create(client, accepted):
    result = client.post(PATH, headers=HEADER, json=BODY)
    assert result.status_code == 200 and result.json() == accepted
    assert result.headers["Cache-Control"] == "no-store"
    assert "Idempotent-Replayed" not in result.headers


@pytest.mark.parametrize(
    "change",
    [
        {"unexpected": KEY},
        {"memo": KEY},
        {"store_request": KEY},
        {"customer_id": str(MENU)},
        {"version": 2},
        {"created_by": dict(actor_type="user", actor_id=str(MENU))},
    ],
)
def test_invalid_server_response_cannot_be_returned_as_an_order(client, accepted, change, caplog):
    accepted.update(change)
    result = client.post(PATH, headers=HEADER, json=BODY)
    assert (result.status_code, result.json()["code"]) == (409, ResultUnavailable.code)
    assert KEY not in result.text and KEY not in caplog.text


def test_no_hasher_never_attempts_a_lookup(client):
    client.app.state.input_hasher = None
    result = client.post(PATH, headers=HEADER, json=BODY)
    assert result.status_code == 503
    assert KEY not in result.text


def test_default_app_excludes_recovery_route():
    settings = DatabaseSettings(_env_file=None, host="127.0.0.1", port=1, app_password="unused")
    app = create_app(settings, TOKENS, input_hasher=HASHER)
    assert all(not p.endswith("/orders/recover") for p in app.openapi()["paths"])
