"""BRIDGE-01 negative fixtures run against the real architecture scanner."""

import json

import pytest

from harness.check import ROOT, architecture_errors

RULES = json.loads((ROOT / "harness/architecture-rules.json").read_text())


@pytest.mark.parametrize(
    "source",
    [
        "from restaurant.orders.public import save",
        "import restaurant as core",
        "import core_api.bridge",
        "import psycopg as db",
        "from sqlalchemy.orm import Session",
        "from psycopg2 import connect",
        "import asyncpg",
        "import sqlite3",
        "from sqlite3.dbapi2 import connect",
        "import pyodbc",
        "import pg8000",
        "from importlib import import_module as load\nload('restaurant')",
        "__import__('psycopg')",
    ],
)
def test_bridge_rejects_core_and_database_dependencies(tmp_path, source):
    path = tmp_path / "apps/kino-bridge/src/worker.py"
    path.parent.mkdir(parents=True)
    path.write_text(source)
    errors, count = architecture_errors(tmp_path, RULES)
    assert count == 1
    assert any("bridge forbidden" in error for error in errors)


def test_bridge_can_use_contracts_without_core(tmp_path):
    path = tmp_path / "apps/kino-bridge/device.py"
    path.parent.mkdir(parents=True)
    path.write_text("from kino_contracts.bridge import BridgeAttempt")
    assert architecture_errors(tmp_path, RULES) == ([], 1)


def test_device_in_separate_interpreter_needs_neither_core_nor_db():
    import subprocess
    import sys
    from uuid import UUID

    from kino_contracts.bridge import BridgeAttempt, BridgeResult

    attempt = BridgeAttempt(
        store_id=UUID(int=1), device_id=UUID(int=2), copy_id=UUID(int=3), attempt_id=UUID(int=4)
    )
    program = """
import sys
sys.path.insert(0, sys.argv[1])
from kino_bridge import BridgeDevice
from kino_contracts.bridge import BridgeAttempt
from uuid import UUID

def approve(attempt, lookup):
    return not lookup and attempt.attempt_id == UUID(int=4)

device = BridgeDevice(UUID(int=1), UUID(int=2), approve, lambda ref: (ref, "failed"))
result = device.handle(BridgeAttempt.model_validate_json(sys.stdin.read()), lookup=False)
assert not {"core_api", "restaurant", "sqlalchemy", "psycopg", "sqlite3"} & sys.modules.keys()
print(result.model_dump_json())
"""
    run = subprocess.run(
        [sys.executable, "-I", "-c", program, str(ROOT / RULES["bridge_root"])],
        input=attempt.model_dump_json(),
        text=True,
        capture_output=True,
        check=True,
        timeout=15,
        env={},
    )
    assert BridgeResult.model_validate_json(run.stdout) == BridgeResult(
        **attempt.model_dump(), status="failed"
    )


@pytest.mark.parametrize(
    "dependency", ["kino-business-core", "psycopg[binary]", "SQLAlchemy", "asyncpg"]
)
def test_bridge_manifest_cannot_add_database_dependencies(tmp_path, dependency):
    path = tmp_path / "apps/kino-bridge/pyproject.toml"
    path.parent.mkdir(parents=True)
    path.write_text(f'[project]\ndependencies = ["{dependency}>=1"]\n')
    errors, _ = architecture_errors(tmp_path, RULES)
    assert any("bridge forbidden dependency" in error for error in errors)
