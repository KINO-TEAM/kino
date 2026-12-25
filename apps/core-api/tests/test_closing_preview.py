"""Local synthetic preview. Never connect to a live store."""

from uuid import UUID

import pytest
from core_api.main import create_app, create_preview_app
from fastapi.testclient import TestClient
from pydantic import SecretStr
from restaurant.access.public import DevTokens
from restaurant.shared.db import DatabaseSettings

TOKENS = DevTokens(SecretStr("t" * 40))


def path(store):
    return f"/v1/stores/{store}/closing/preview"


def sample(store):
    header = dict(
        store_id=str(store),
        business_date="2026-12-21",
        cutoff="03:00",
        channel="baemin",
        currency="KRW",
        basis="order_total",
        discounts="after_store_discount",
        cancellations="partial_on_order_day",
        row_unit="order",
    )
    return dict(
        base=header | dict(source="synthetic-pos", rows=[dict(local_id=1, total=24900)]),
        other=header | dict(source="synthetic-channel", rows=[dict(local_id=1, total=25300)]),
    )


def test_preview_fails_closed():
    settings = DatabaseSettings(
        _env_file=None, app_password=SecretStr("synthetic"), name="kino_test", host="127.0.0.1"
    )
    app = create_app(settings, TOKENS)
    assert TestClient(app).post(path(UUID(int=1))).status_code == 404
    assert not any("closing" in p for p in app.openapi()["paths"])
    paths = create_preview_app(settings, TOKENS).openapi()["paths"]
    assert not any("orders" in p or "menu" in p for p in paths)
    assert path("{store_id}") in paths
    for patch in ({"name": "other"}, {"host": "example.invalid"}):
        with pytest.raises(ValueError):
            create_preview_app(settings.model_copy(update=patch), TOKENS)
    with pytest.raises(ValueError):
        create_preview_app(settings, None)


@pytest.mark.integration
def test_access_and_recovery(migrated_database, members):
    store, other = members["store"], members["other"]
    with TestClient(create_preview_app(migrated_database, TOKENS)) as client:
        assert client.post(path(store), json=sample(store)).status_code == 401
        for role, target, status in [
            ("staff", store, 403),
            ("owner", other, 404),
            ("both", other, 403),
            ("both", store, 200),
        ]:
            client.headers["authorization"] = f"Bearer {TOKENS.issue(members[role])}"
            result = client.post(path(target), json=sample(target))
            assert result.status_code == status
        assert result.json() == dict(scope="totals", base_total=24900, other_total=25300, delta=400)
        for side in ("base", "other"):
            data = sample(store)
            data[side]["store_id"] = str(other)
            result = client.post(path(store), json=data)
            assert result.status_code == 404
            assert str(other) not in result.text
        assert client.post(path(store), json=sample(store)).json()["delta"] == 400


@pytest.mark.integration
def test_raw_values_never_echo(migrated_database, members, caplog):
    store = members["store"]
    marker = "forbidden_test_input"
    with TestClient(create_preview_app(migrated_database, TOKENS)) as client:
        client.headers.update(
            {
                "authorization": f"Bearer {TOKENS.issue(members['owner'])}",
                "content-type": "application/json",
                "x-correlation-id": marker,
            }
        )
        for body, status in [
            (marker, 422),
            ('{"' + marker + '":1}', 422),
            (marker * 10000, 413),
            (iter([b"x" * 40000, b"y" * 40000]), 413),
        ]:
            response = client.post(path(store), content=body)
            assert response.status_code == status
            assert marker not in response.text + str(response.headers) + caplog.text
            UUID(response.headers["x-correlation-id"])
        assert (
            client.post(
                path(store), content="{}", headers={"content-type": "text/plain"}
            ).status_code
            == 415
        )
