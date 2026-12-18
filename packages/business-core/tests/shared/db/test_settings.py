import logging
import traceback

import pytest
from restaurant.shared.db import DatabaseSettings, SettingsError


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch, tmp_path):
    names = ("HOST", "PORT", "NAME", "APP_USER", "APP_PASSWORD", "IDLE_IN_TRANSACTION_SECONDS")
    for name in names:
        monkeypatch.delenv(f"KINO_DB_{name}", raising=False)
    monkeypatch.chdir(tmp_path)


def test_defaults_point_to_local_db_with_app_role(monkeypatch):
    monkeypatch.setenv("KINO_DB_APP_PASSWORD", "p@ss/word")
    url = DatabaseSettings().url
    assert (url.drivername, url.username, url.password) == (
        "postgresql+psycopg",
        "kino_app",
        "p@ss/word",
    )
    assert (url.host, url.port, url.database) == ("127.0.0.1", 54329, "kino_dev")


def test_missing_app_password_fails_at_startup():
    with pytest.raises(SettingsError, match="app_password: missing"):
        DatabaseSettings()


def test_app_settings_hide_password_and_ignore_other_roles(monkeypatch):
    monkeypatch.setenv("KINO_DB_APP_PASSWORD", "app-hidden")
    monkeypatch.setenv("KINO_DB_MIGRATOR_PASSWORD", "migrator-hidden")
    settings = DatabaseSettings()
    assert "app-hidden" not in repr(settings) + str(settings.url)
    assert not any("migrator" in name for name in DatabaseSettings.model_fields)


def test_settings_error_carries_no_value_from_env_file(tmp_path, caplog):
    """문자열뿐 아니라 구조화된 오류와 연결된 예외에도 .env 값이 없어야 한다."""
    (tmp_path / ".env").write_text(
        "KINO_DB_PORT=port-hidden\nKINO_DB_MIGRATOR_PASSWORD=db-hidden\nOTHER_KEY=other-hidden\n"
    )
    with pytest.raises(SettingsError) as caught:
        DatabaseSettings()
    error = caught.value
    try:
        raise error
    except SettingsError:
        logging.getLogger("startup").exception("startup failed")
    assert error.__cause__ is None and error.__context__ is None
    assert not hasattr(error, "errors")
    visible = "".join(traceback.format_exception(error)) + repr(error.args) + caplog.text
    assert "hidden" not in visible
    assert "port: int_parsing" in str(error)


def test_idle_in_transaction_limit_can_change_but_not_disappear(monkeypatch):
    monkeypatch.setenv("KINO_DB_APP_PASSWORD", "x")
    assert DatabaseSettings().idle_in_transaction_seconds == 30
    monkeypatch.setenv("KINO_DB_IDLE_IN_TRANSACTION_SECONDS", "60")
    assert DatabaseSettings().idle_in_transaction_seconds == 60
    for unsafe in ("0", "-1", "301"):
        monkeypatch.setenv("KINO_DB_IDLE_IN_TRANSACTION_SECONDS", unsafe)
        with pytest.raises(SettingsError, match="idle_in_transaction_seconds"):
            DatabaseSettings()
