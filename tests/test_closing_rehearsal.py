"""FIELD-02 checks only synthetic evidence. No field approval is inferred."""

from dataclasses import replace

import pytest

from fixtures.closing.discovery import assess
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
    "change,scope,reason",
    [
        ({"independent": False}, "stop", "duplicate_source"),
        ({"independent": None}, "hold", "source"),
        ({"requires_reentry": True}, "stop", "reentry"),
        ({"permitted": None}, "hold", "permission"),
        ({"source": "synthetic-pos"}, "stop", "duplicate_source"),
        ({"verified_key": None}, "totals", "no_common_key"),
        ({"channel": "yogiyo"}, "hold", "channel"),
    ],
)
def test_stop_before_disclosure(change, scope, reason):
    sample = pairs()
    base, other = sample[-1]
    sample[-1] = (base, replace(other, **change))
    decision = assess(*sample[-1])
    assert (decision.scope, decision.reason) == (scope, reason)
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


def test_verified_reordered_pairs_are_not_rejected_by_fixture_identity():
    assert compare(pairs()[::-1]) == compare(pairs())


@pytest.mark.parametrize(
    "field", ["store", "at", "cutoff", "discounts", "cancellations", "verified_key"]
)
def test_consistent_pair_does_not_override_batch(field):
    from datetime import time, timedelta
    from uuid import UUID

    items = pairs()
    changes = {
        "store": UUID(int=99),
        "at": items[0][0].at + timedelta(days=1),
        "cutoff": time(4),
        "discounts": "no_discount",
        "cancellations": "no_cancellation",
        "verified_key": "synthetic-S01",
    }
    items[1] = tuple(replace(row, **{field: changes[field]}) for row in items[1])
    assert assess(*items[1]).scope == "order"
    assert compare(items) is None


def test_only_two_sample_orders():
    assert compare(pairs()[:1]) is None
    assert compare(pairs() + pairs()[:1]) is None
