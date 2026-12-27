"""Opt-in routes. Validation and authentication require no database connection."""

from uuid import UUID

import pytest
from core_api import access_errors
from core_api.dependencies import get_current_user
from core_api.rest.catalog_changes import create_catalog_changes_router
from fastapi import FastAPI
from fastapi.testclient import TestClient
from restaurant.access.public import AuthenticatedUser
from restaurant.catalog.public import CatalogPolicy
from restaurant.shared.idempotency import InputHasher

STORE, ACTOR, ITEM = (UUID(int=i) for i in range(1, 4))
ROOT = f"/v1/stores/{STORE}/catalog"
PLAN = dict(
    store_id=str(STORE),
    increase=None,
    items=[
        dict(
            menu_item_id=str(ITEM),
            version=1,
            price=dict(amount=100, currency="KRW"),
            sale_status="on_sale",
            new_price=dict(amount=100, currency="KRW"),
            new_sale_status="sold_out",
            channel=None,
            size=None,
        )
    ],
)
POLICY = CatalogPolicy(lambda *_: False, lambda *_: None, lambda *_: None)


def client(policy=POLICY, *, login=True, hasher=None):
    app = FastAPI()
    access_errors.install(app)
    app.state.input_hasher = hasher
    app.state.token_verifier = None
    app.state.unit_of_work = None
    if login:
        app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(ACTOR)
    app.include_router(create_catalog_changes_router(policy))
    return TestClient(app, headers={"Idempotency-Key": "test-change"})


def test_missing_settings_and_manager_deny_writes():
    body = {"plan": PLAN}
    path = ROOT + "/changes"
    assert client(None).post(path, json=body).status_code == 404
    assert client(login=False).post(path, json=body).status_code == 401
    assert client().post(path, json=body).status_code == 503
    configured = client(hasher=InputHasher(1, {1: b"h" * 32}))
    assert configured.post(path, json=body).status_code == 403
    assert (
        configured.post(
            ROOT + "/pizza-prices/quote",
            json={"menu_item_ids": [str(ITEM)], "increase": {"amount": 1, "currency": "KRW"}},
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "extra",
    [{"manager": True}, {"pin_verified": True}, {"approval_id": True}, {"pin": "fake-value"}],
)
def test_client_cannot_assert_authority(extra):
    result = client().post(ROOT + "/changes", json=dict(plan=PLAN, **extra))
    assert result.status_code == 422
    assert "fake-value" not in result.text


def test_item_quote_forbids_price_injection_and_rejects_unmapped_manager():
    path = ROOT + f"/menu-items/{ITEM}/quote"
    assert client().post(path, json={"new_sale_status": "sold_out"}).status_code == 403
    for data in (
        {"price": {"amount": 1, "currency": "KRW"}},
        {"new_price": {"amount": True, "currency": "KRW"}},
        {"new_sale_status": "sold_out", "channel": "external"},
    ):
        assert client().post(path, json=data).status_code == 422
