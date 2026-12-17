"""개발용 인증은 KINO_ENV=development인 로컬에서만 켜진다."""

import pytest
from restaurant.access.public import DevTokens, dev_token_verifier, dev_tokens
from restaurant.shared.db import DatabaseSettings, SettingsError
from restaurant.shared.db.local_only import NotLocalDatabaseError

SECRET = "s" * 40
ENABLED = {"KINO_ENV": "development", "KINO_DEV_AUTH_SECRET": SECRET}


def database(host: str = "127.0.0.1") -> DatabaseSettings:
    return DatabaseSettings(host=host, app_password="unused")


def test_enabled_only_when_development_is_declared():
    assert isinstance(dev_token_verifier(database(), ENABLED), DevTokens)


@pytest.mark.parametrize("env", [None, "", "production", "staging", "dev", "Development"])
def test_a_secret_alone_does_not_enable_it(env):
    environ = {"KINO_DEV_AUTH_SECRET": SECRET} | ({} if env is None else {"KINO_ENV": env})
    assert dev_token_verifier(database(), environ) is None


def test_issuing_needs_the_flag_and_secret_but_no_database():
    """토큰 발급 프로세스는 DB 설정과 비밀번호를 받지 않는다."""
    assert isinstance(dev_tokens(ENABLED), DevTokens)
    assert dev_tokens({"KINO_DEV_AUTH_SECRET": SECRET}) is None
    with pytest.raises(SettingsError):
        dev_tokens({"KINO_ENV": "development"})


def test_env_file_alone_does_not_enable_it(tmp_path, monkeypatch):
    """.env가 서버로 복사돼도 켜지지 않는다. 실행한 쪽이 환경변수로 밝혀야 한다."""
    (tmp_path / ".env").write_text("".join(f"{k}={v}\n" for k, v in ENABLED.items()))
    monkeypatch.chdir(tmp_path)
    assert dev_token_verifier(database(), {}) is None


def test_development_with_a_remote_database_does_not_start():
    with pytest.raises(NotLocalDatabaseError):
        dev_token_verifier(database(host="db.example.com"), ENABLED)


@pytest.mark.parametrize("secret", [None, "", "too-short-secret"])
def test_development_without_a_usable_secret_does_not_start(secret):
    environ = {"KINO_ENV": "development"} | (
        {} if secret is None else {"KINO_DEV_AUTH_SECRET": secret}
    )
    with pytest.raises(SettingsError) as caught:
        dev_token_verifier(database(), environ)
    assert "KINO_DEV_AUTH_SECRET" in str(caught.value)
    assert not secret or secret not in str(caught.value)
