import runpy
from pathlib import Path

import pytest

demo = runpy.run_path(str(Path(__file__).parents[1] / "apps/core-api/demo_db.py"))
remote = {
    "KINO_DEMO_PASSWORD": "synthetic",
    "KINO_DEMO_HOST": "db.abcdefghijklmnopqrst.supabase.co",
    "KINO_DEMO_CA": "/demo/root.crt",
}


def test_sql_only_creates_new_objects():
    sql = demo["bootstrap"]()
    assert sql.startswith("BEGIN;") and sql.strip().endswith("COMMIT;")
    assert "REVOKE ALL ON SCHEMA public" not in sql
    assert "ALTER OWNER" not in sql and "PASSWORD" not in sql
    assert "CREATE ROLE kino_app LOGIN" in sql
    assert "ALTER TABLE orders.orders ENABLE ROW LEVEL SECURITY" in sql
    assert "anon" in sql and "authenticated" in sql and "service_role" in sql
    assert "REVOKE EXECUTE ON FUNCTION public.current_store_id()" in sql


@pytest.mark.parametrize(
    "change",
    [
        {"KINO_DEMO_HOST": "db.abcdefghijklmnopqrst.supabase.co.example"},
        {"KINO_DEMO_HOST": "127.0.0.1"},
        {"KINO_DEMO_CA": ""},
        {"KINO_DEMO_PASSWORD": ""},
        {"PGHOSTADDR": "127.0.0.1"},
        {"KINO_DB_HOST": "localhost"},
        {"KINO_ENV": "development"},
    ],
)
def test_remote_rejects_unsafe_environment(change):
    with pytest.raises(ValueError):
        demo["settings"]("remote", remote | change)


def test_remote_tls_and_fixed_role():
    url = demo["settings"]("remote", remote).url
    assert url.username == "kino_app" and url.port == 5432
    assert url.query["sslmode"] == "verify-full"
    assert url.query["sslrootcert"] == remote["KINO_DEMO_CA"]
    with pytest.raises(ValueError):
        demo["settings"]("local", remote)


def test_cli_hides_connection_failure(monkeypatch, capsys):
    import sys

    import sqlalchemy

    def fail_before_connect(*args, **kwargs):
        raise RuntimeError("synthetic secret")

    monkeypatch.setattr(sqlalchemy.engine.Engine, "connect", fail_before_connect)
    monkeypatch.setattr(sys, "argv", ["demo_db.py", "local"])
    monkeypatch.setattr("os.environ", {"KINO_DEMO_PASSWORD": "synthetic secret"})
    with pytest.raises(SystemExit) as error:
        runpy.run_path(demo["__file__"], run_name="__main__")
    assert "데모 실패" in str(error.value)
    assert "synthetic" not in str(error.value) + str(capsys.readouterr())
