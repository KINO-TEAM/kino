"""로컬 전용 명령이 다른 DB로 향하지 않는지 확인한다. 모두 접속하기 전에 거부돼야 한다."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from restaurant.shared.db import DatabaseSettings
from restaurant.shared.db.local_only import NotLocalDatabaseError, require_local_target

ROOT = Path(__file__).resolve().parents[5]


def settings(host: str) -> DatabaseSettings:
    return DatabaseSettings(host=host, app_password="unused")


@pytest.mark.parametrize("host", ["127.0.0.1", "::1", "localhost"])
def test_loopback_host_is_allowed(host):
    require_local_target(settings(host), environ={})


@pytest.mark.parametrize(
    "host", ["db.example.com", "10.0.0.5", "127.0.0.1,db.example.com", "", "/var/run/postgresql"]
)
def test_other_hosts_are_rejected(host):
    with pytest.raises(NotLocalDatabaseError):
        require_local_target(settings(host), environ={})


@pytest.mark.parametrize("name", ["PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE", "PGSYSCONFDIR"])
def test_libpq_variables_that_redirect_the_connection_are_rejected(name):
    with pytest.raises(NotLocalDatabaseError, match=name):
        require_local_target(settings("127.0.0.1"), environ={name: "203.0.113.9"})


def alembic(directory: Path, **variables: str) -> str:
    """README처럼 Alembic을 직접 실행한다. 부모 환경의 DB 변수는 넘기지 않는다."""
    environ = {k: v for k, v in os.environ.items() if not k.startswith(("KINO_DB_", "PG"))}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(ROOT / "pyproject.toml"), "current"],
        cwd=directory,
        env=environ | variables,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0
    return result.stdout + result.stderr


@pytest.mark.parametrize(
    "variables", [{"KINO_DB_HOST": "203.0.113.9"}, {"PGHOSTADDR": "203.0.113.9"}]
)
def test_alembic_refuses_remote_target_before_connecting(tmp_path, variables):
    output = alembic(tmp_path, KINO_DB_MIGRATOR_PASSWORD="unused", **variables)
    assert "NotLocalDatabaseError" in output
    assert "OperationalError" not in output


def test_alembic_settings_error_hides_env_values(tmp_path):
    (tmp_path / ".env").write_text("KINO_DB_APP_PASSWORD=db-hidden\nOTHER_KEY=other-hidden\n")
    output = alembic(tmp_path)
    assert "migrator_password: missing" in output
    assert "hidden" not in output
