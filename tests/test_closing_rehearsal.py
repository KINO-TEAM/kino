"""FIELD-02 checks only synthetic evidence. No field approval is inferred."""

from dataclasses import replace

import pytest

from fixtures.closing.field import compare, missing_checks, pairs


def test_reconcile_both_orders():
    result = compare(pairs())
    assert result.scope == "orders"
    assert result.delta == 0
    assert [(d.common_key, d.delta) for d in result.differences] == [
        ("synthetic-S01", 400),
        ("synthetic-S02", -400),
    ]
    assert missing_checks() == {"pos-ledger": 10, "independent-source": 10}


@pytest.mark.parametrize(
    "change",
    [
        {"independent": False},
        {"independent": None},
        {"requires_reentry": True},
        {"permitted": None},
        {"source": "synthetic-pos"},
        {"verified_key": None},
        {"channel": "yogiyo"},
    ],
)
def test_stop_before_disclosure(change):
    sample = pairs()
    base, other = sample[-1]
    sample[-1] = (base, replace(other, **change))
    assert compare(sample) is None
    assert compare(pairs()).scope == "orders"


def test_preview_http_matches_the_drill():
    from contextlib import contextmanager
    from types import SimpleNamespace
    from uuid import UUID

    from core_api.dependencies import get_store_access
    from core_api.main import create_preview_app
    from fastapi.testclient import TestClient
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens, Permission, Role
    from restaurant.shared.db import DatabaseSettings

    from fixtures.closing.field import STORE, checked_request

    actor = UUID(int=3)

    @contextmanager
    def open_store(user, store_id, permission):
        assert (user.id, store_id, permission) == (actor, STORE, Permission.ORDER_READ)
        yield SimpleNamespace(role=Role.OWNER, store_id=STORE)

    settings = DatabaseSettings(
        _env_file=None, host="127.0.0.1", name="kino_test", app_password=SecretStr("synthetic")
    )
    tokens = DevTokens(SecretStr("t" * 40))
    app = create_preview_app(settings, tokens)
    app.dependency_overrides[get_store_access] = lambda: SimpleNamespace(open=open_store)
    client = TestClient(app)
    response = client.post(
        f"/v1/stores/{STORE}/closing/preview",
        headers={"Authorization": f"Bearer {tokens.issue(actor)}"},
        json=checked_request(pairs()).model_dump(mode="json"),
    )
    assert response.status_code == 200
    assert response.json() == compare(pairs()).model_dump(mode="json")
