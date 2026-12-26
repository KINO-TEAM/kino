"""Exercise the synthetic server factory without opening a connection."""

from unittest.mock import Mock

import pytest
from restaurant.shared.db import DatabaseSettings

from scripts import dev_api


@pytest.mark.parametrize(
    ("name", "enabled"), [("kino_dev", True), ("kino_test", True), ("other", False)]
)
def test_recovery_only_for_local_synthetic_database(monkeypatch, name, enabled):
    db = DatabaseSettings(_env_file=None, host="127.0.0.1", name=name, app_password="unused")
    monkeypatch.setattr(dev_api, "DatabaseSettings", lambda: db)
    monkeypatch.setenv("KINO_ENV", "development")
    monkeypatch.setenv("KINO_DEV_AUTH_SECRET", "a" * 32)
    monkeypatch.setenv("KINO_DEV_INPUT_SECRET", "b" * 32)
    factory = Mock()
    monkeypatch.setattr(dev_api, "create_app", factory)
    dev_api.create_dev_app()
    assert factory.call_args.kwargs.get("order_recovery", False) is enabled
