import pytest
from core_api.main import create_app
from fastapi.testclient import TestClient
from restaurant.shared.db import DatabaseSettings, SettingsError


def unreachable() -> DatabaseSettings:
    return DatabaseSettings(host="127.0.0.1", port=1, app_password="unused")


def test_live_does_not_need_the_database():
    with TestClient(create_app(unreachable())) as client:
        response = client.get("/health/live")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_ready_returns_503_without_connection_details(caplog):
    with TestClient(create_app(unreachable())) as client:
        response = client.get("/health/ready")
    assert (response.status_code, response.json()) == (503, {"status": "unavailable"})
    assert "kino_app" not in response.text + caplog.text


def test_app_does_not_start_without_password(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("KINO_DB_APP_PASSWORD", raising=False)
    with pytest.raises(SettingsError):
        create_app()


@pytest.mark.integration
def test_ready_queries_postgresql_as_app_role(migrated_database):
    with TestClient(create_app(migrated_database)) as client:
        response = client.get("/health/ready")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})
