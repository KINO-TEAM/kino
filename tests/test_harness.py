"""Real negative fixtures: these prove the harness detects common violations."""

import json
from pathlib import Path

import pytest

from harness.check import (
    ROOT,
    architecture_errors,
    compose_errors,
    doc_errors,
    line_ending_errors,
    tdd_errors,
    toolchain_errors,
)

RULES = json.loads((ROOT / "harness/architecture-rules.json").read_text())


def write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def core(root: Path, path: str, text: str) -> None:
    write(root, RULES["core_root"] + "/" + path, text)


@pytest.mark.parametrize(
    "source",
    [
        "from restaurant.inventory.repository import Stock",
        "from ..inventory.repository import Stock",
        "from restaurant import inventory",
        "import restaurant.inventory.repository",
    ],
)
def test_reject_cross_module_internal_import(tmp_path, source):
    core(tmp_path, "orders/service.py", source)
    errors, count = architecture_errors(tmp_path, RULES)
    assert count == 1
    assert any("public" in error for error in errors)


def test_allow_public_boundary_in_path_with_spaces(tmp_path):
    root = tmp_path / "my kino"
    core(root, "orders/service.py", "from restaurant.inventory.public import ReserveStock")
    assert architecture_errors(root, RULES) == ([], 1)


def test_package_relative_import(tmp_path):
    core(tmp_path, "orders/__init__.py", "from ..inventory.repository import Stock")
    assert architecture_errors(tmp_path, RULES)[0]


@pytest.mark.parametrize("dependency", ["sqlalchemy", "fastapi", "openai", "mcp"])
def test_domain_rejects_infrastructure(tmp_path, dependency):
    core(tmp_path, "orders/domain/model.py", f"import {dependency}")
    assert any("domain forbidden" in e for e in architecture_errors(tmp_path, RULES)[0])


@pytest.mark.parametrize(
    "source",
    [
        "from restaurant.shared.db import Base",
        "from restaurant.shared import db",
        "from ...shared.db.base import Base",
    ],
)
def test_domain_rejects_shared_database_foundation(tmp_path, source):
    core(tmp_path, "orders/domain/model.py", source)
    assert "domain cannot import shared.db" in architecture_errors(tmp_path, RULES)[0][0]


def test_domain_allows_pure_shared_and_repository_uses_shared_db(tmp_path):
    core(tmp_path, "orders/domain/model.py", "from restaurant.shared.money import Money")
    core(tmp_path, "orders/repository.py", "from restaurant.shared.db import Base")
    assert architecture_errors(tmp_path, RULES)[0] == []


def test_domain_cannot_use_other_domain_even_public(tmp_path):
    core(tmp_path, "orders/domain/model.py", "from restaurant.inventory.public import Stock")
    assert any("another module" in e for e in architecture_errors(tmp_path, RULES)[0])


def test_cycle_is_rejected(tmp_path):
    core(tmp_path, "orders/service.py", "from restaurant.inventory.public import Stock")
    core(tmp_path, "inventory/service.py", "from restaurant.orders.public import Order")
    assert any("cycle" in e for e in architecture_errors(tmp_path, RULES)[0])


@pytest.mark.parametrize("dependency", ["sqlalchemy", "psycopg", "restaurant"])
def test_agent_cannot_access_database_or_core(tmp_path, dependency):
    write(tmp_path, RULES["agent_root"] + "/main.py", f"import {dependency}")
    assert any("agent forbidden" in e for e in architecture_errors(tmp_path, RULES)[0])


def test_workflow_can_coordinate_public_services(tmp_path):
    core(tmp_path, "workflows/create.py", "from restaurant.orders.public import CreateOrder")
    assert architecture_errors(tmp_path, RULES)[0] == []


def test_module_cannot_depend_on_workflow(tmp_path):
    core(tmp_path, "orders/service.py", "from restaurant.workflows import CreateOrder")
    assert architecture_errors(tmp_path, RULES)[0]


def test_shared_cannot_import_module(tmp_path):
    core(tmp_path, "shared/id.py", "from restaurant.orders.public import Order")
    assert architecture_errors(tmp_path, RULES)[0]


def test_missing_and_broken_docs_are_rejected(tmp_path):
    write(tmp_path, "README.md", "[missing](gone.md)")
    errors = doc_errors(tmp_path, RULES)
    assert any("missing required" in e for e in errors)
    assert any("broken" in e for e in errors)


def test_valid_links_and_examples(tmp_path):
    write(
        tmp_path, "README.md", "[doc](docs/a.md) [web](https://example.org)\n```\n[x](no.md)\n```"
    )
    write(tmp_path, "docs/a.md", "[back](../README.md)")
    assert doc_errors(tmp_path, {"required_docs": ["README.md"]}) == []


def test_nonportable_link_rejected(tmp_path):
    write(tmp_path, "README.md", "[outside](/etc/hosts)")
    assert doc_errors(tmp_path, {"required_docs": []})


def test_toolchain_drift_rejected(tmp_path):
    for name in ("harness/toolchain.json", "package.json", ".python-version", ".node-version"):
        write(tmp_path, name, (ROOT / name).read_text())
    write(tmp_path, "uv.lock", "fixture")
    write(tmp_path, "pnpm-lock.yaml", "fixture")
    assert toolchain_errors(tmp_path) == []
    write(tmp_path, ".node-version", "22")
    assert "Node version sources disagree" in toolchain_errors(tmp_path)


def test_product_absence_is_explicit(tmp_path):
    assert architecture_errors(tmp_path, RULES) == ([], 0)


@pytest.mark.parametrize("entry", RULES["entry_roots"])
@pytest.mark.parametrize(
    "source",
    [
        "from restaurant.orders.repository import OrderRepository",
        "from restaurant import orders",
        "import restaurant.orders.domain.model",
    ],
)
def test_entry_point_rejects_module_internals(tmp_path, entry, source):
    write(tmp_path, f"{entry}/routes.py", source)
    errors, count = architecture_errors(tmp_path, RULES)
    assert count == 1
    assert any("entry point must use module public" in e for e in errors)


@pytest.mark.parametrize(
    "source",
    [
        "from restaurant.orders.public import CreateOrder",
        "from restaurant.workflows.create import PlaceOrder",
        "from restaurant.shared.ids import StoreId",
    ],
)
def test_entry_point_allows_public_services(tmp_path, source):
    write(tmp_path, "apps/core-api/routes.py", source)
    assert architecture_errors(tmp_path, RULES) == ([], 1)


@pytest.mark.parametrize(
    "source",
    [
        "from restaurant.orders.repository import OrderRepository",
        "from ..repository import OrderRepository",
        "from .. import service",
    ],
)
def test_domain_rejects_own_outer_layers(tmp_path, source):
    core(tmp_path, "orders/domain/model.py", source)
    assert any("outer layers" in e for e in architecture_errors(tmp_path, RULES)[0])


def test_domain_allows_own_domain_and_shared(tmp_path):
    core(
        tmp_path,
        "orders/domain/model.py",
        "from restaurant.orders.domain.money import Money\n"
        "from .status import Status\n"
        "from restaurant.shared.ids import StoreId",
    )
    assert architecture_errors(tmp_path, RULES)[0] == []


def test_launcher_accepts_newer_python_and_rejects_old(monkeypatch):
    from scripts import dev

    monkeypatch.setattr(dev.shutil, "which", lambda tool: f"/usr/bin/{tool}")
    monkeypatch.setattr(dev.subprocess, "check_output", lambda *a, **k: "v24.0.0")
    monkeypatch.setattr(dev.sys, "version_info", (3, 13, 1))
    dev.require_runtime()
    monkeypatch.setattr(dev.sys, "version_info", (3, 9, 6))
    with pytest.raises(RuntimeError, match="KINO_PYTHON"):
        dev.require_runtime()


def test_crlf_and_missing_gitattributes_rejected(tmp_path):
    assert any(".gitattributes" in e for e in line_ending_errors(tmp_path))
    write(tmp_path, ".gitattributes", "* text=auto eol=lf\n")
    write(tmp_path, "docs/a.md", "ok\n")
    assert line_ending_errors(tmp_path) == []
    (tmp_path / "kino").write_bytes(b"#!/bin/sh\r\necho hi\r\n")
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\r\n")
    assert line_ending_errors(tmp_path) == ["kino: CRLF line endings; use LF"]


@pytest.mark.parametrize(
    ("platform", "env"),
    [("win32", {}), ("cygwin", {}), ("msys", {}), ("linux", {"MSYSTEM": "MINGW64"})],
)
def test_native_windows_points_to_wsl2(platform, env):
    from scripts import dev

    errors, _ = dev.platform_problems(platform, env, "", "C:/Users/me/kino")
    assert errors and "WSL2" in errors[0]


@pytest.mark.parametrize(
    ("release", "root", "expected"),
    [
        ("6.6.87.2-microsoft-standard-WSL2", "/home/me/kino", []),
        ("6.6.87.2-microsoft-standard-WSL2", "/mnt/c/Users/me/kino", ["Windows drive"]),
        ("4.4.0-19041-Microsoft", "/home/me/kino", ["WSL1"]),
        ("6.8.0-1015-azure", "/mnt/c/data/kino", []),
        ("24.6.0", "/Users/me/kino", []),
    ],
)
def test_wsl_location_warnings(release, root, expected):
    from scripts import dev

    errors, warnings = dev.platform_problems("linux", {}, release, root)
    assert errors == []
    assert len(warnings) == len(expected)
    assert all(word in warning for word, warning in zip(expected, warnings, strict=True))


def compose_fixture(root: Path, image: str) -> None:
    write(root, "harness/toolchain.json", json.dumps({"postgres": "17.12"}))
    write(root, "compose.yaml", f"services:\n  db:\n    image: {image}\n")


@pytest.mark.parametrize(
    ("image", "expected"),
    [
        ("postgres:17.12-trixie", None),
        ("postgres:17.12", None),
        ("postgres:latest", "not pinned"),
        ("postgres", "not pinned"),
        ("postgres:18.1", "!= toolchain"),
        ("redis:7.4", "postgres image missing"),
    ],
)
def test_compose_image_pinned_to_toolchain(tmp_path, image, expected):
    compose_fixture(tmp_path, image)
    errors = compose_errors(tmp_path)
    assert (errors == []) if expected is None else any(expected in e for e in errors)


def test_repository_compose_matches_toolchain():
    assert compose_errors(ROOT) == []


def test_docker_problem_reports_first_missing_piece():
    from scripts import dev

    def fake(failing):
        return lambda args: (1, "") if args[:2] == failing else (0, "ok")

    assert "CLI" in dev.docker_problem(fake(["docker", "--version"]))
    assert "Compose" in dev.docker_problem(fake(["docker", "compose"]))
    assert "daemon" in dev.docker_problem(fake(["docker", "info"]))
    assert dev.docker_problem(lambda args: (0, "ok")) is None


@pytest.mark.parametrize(
    ("platform", "release", "word"),
    [
        ("darwin", "", "Docker Desktop for Mac"),
        ("linux", "6.6.87.2-microsoft-standard-WSL2", "WSL integration"),
        ("linux", "6.8.0-1015-azure", "Docker Engine"),
    ],
)
def test_docker_hint_per_platform(platform, release, word):
    from scripts import dev

    assert word in dev.docker_hint(platform, release)


def test_ensure_env_fills_password_once_and_never_overwrites(tmp_path):
    from scripts import dev

    write(tmp_path, ".env.example", "# c\nKINO_DB_USER=kino\nKINO_DB_PASSWORD=\n")
    assert dev.ensure_env(tmp_path, token=lambda n: "generated")
    env = dev.read_env(tmp_path / ".env")
    assert env == {"KINO_DB_USER": "kino", "KINO_DB_PASSWORD": "generated"}
    assert (tmp_path / ".env").stat().st_mode & 0o077 == 0
    (tmp_path / ".env").write_text("KINO_DB_PASSWORD=mine\n")
    assert not dev.ensure_env(tmp_path, token=lambda n: "other")
    assert dev.read_env(tmp_path / ".env")["KINO_DB_PASSWORD"] == "mine"


def test_ensure_env_adds_only_missing_passwords_to_existing_file(tmp_path):
    from scripts import dev

    write(
        tmp_path,
        ".env.example",
        "KINO_DB_PORT=54329\nKINO_DB_PASSWORD=\nKINO_DB_APP_PASSWORD=\nKINO_DB_MIGRATOR_PASSWORD=\n",
    )
    original = "# my notes\nOTHER=1\nKINO_DB_PASSWORD=mine\nKINO_DB_APP_PASSWORD=\n"
    write(tmp_path, ".env", original.rstrip("\n"))
    assert dev.ensure_env(tmp_path, token=lambda n: "generated") == [
        "KINO_DB_APP_PASSWORD",
        "KINO_DB_MIGRATOR_PASSWORD",
    ]
    assert (tmp_path / ".env").read_text().startswith(original.rstrip("\n"))
    assert dev.read_env(tmp_path / ".env") == {
        "OTHER": "1",
        "KINO_DB_PASSWORD": "mine",
        "KINO_DB_APP_PASSWORD": "generated",
        "KINO_DB_MIGRATOR_PASSWORD": "generated",
    }
    assert dev.ensure_env(tmp_path, token=lambda n: "again") == []


def test_env_example_has_names_but_no_password():
    from scripts import dev

    example = dev.read_env(ROOT / ".env.example")
    passwords = {name for name in example if name.endswith("_PASSWORD")}
    assert passwords == {"KINO_DB_PASSWORD", *dev.ROLE_PASSWORDS}
    assert not any(example[name] for name in passwords)
    assert set(dev.DB_DEFAULTS) <= set(example)


def test_dev_auth_secret_is_generated_like_passwords(tmp_path):
    from scripts import dev

    assert dev.read_env(ROOT / ".env.example")["KINO_DEV_AUTH_SECRET"] == ""
    assert "KINO_ENV" not in dev.read_env(ROOT / ".env.example")
    write(tmp_path, ".env.example", "KINO_DEV_AUTH_SECRET=\n")
    assert dev.ensure_env(tmp_path) == ["KINO_DEV_AUTH_SECRET"]
    assert len(dev.read_env(tmp_path / ".env")["KINO_DEV_AUTH_SECRET"]) >= 32


def test_only_api_and_token_commands_declare_development(tmp_path, monkeypatch):
    """DB 명령은 개발용 인증을 켜지 않는다. 자식 환경은 test_child_environment.py가 본다."""
    from scripts import dev

    write(tmp_path, ".env", "KINO_DEV_AUTH_SECRET=mine\nKINO_DB_APP_PASSWORD=app\n")
    monkeypatch.setattr(dev, "ROOT", tmp_path)
    for name in ("KINO_ENV", "KINO_DEV_AUTH_SECRET"):
        monkeypatch.setenv(name, "from-shell")
    assert not {"KINO_ENV", "KINO_DEV_AUTH_SECRET"} & set(dev.local_environment())
    for environ in (dev.api_environment(), dev.token_environment()):
        assert (environ["KINO_ENV"], environ["KINO_DEV_AUTH_SECRET"]) == ("development", "mine")
    assert dev.api_environment()["KINO_DB_HOST"] == "127.0.0.1"
    assert dev.api_environment()["KINO_DB_APP_PASSWORD"] == "app"
    assert not [name for name in dev.token_environment() if name.startswith("KINO_DB_")]


def test_database_commands_never_print_role_passwords(tmp_path, monkeypatch, capsys):
    from scripts import dev

    write(
        tmp_path,
        ".env",
        "KINO_DB_PASSWORD=a-hidden\nKINO_DB_APP_PASSWORD=b-hidden\nKINO_DB_MIGRATOR_PASSWORD=c-hidden\n",
    )
    write(tmp_path, "scripts/db_roles.sql", "select 1;")
    calls = []
    monkeypatch.setattr(dev, "ROOT", tmp_path)
    monkeypatch.setattr(dev.subprocess, "run", lambda args, **kw: calls.append((args, kw)))
    dev.apply_roles("kino_dev")
    (args, kwargs) = calls[0]
    assert "hidden" not in " ".join(args) + capsys.readouterr().out
    assert kwargs["env"]["KINO_DB_APP_PASSWORD"] == "b-hidden"


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ('A="abc def"', "abc def"),
        ("A='abc'", "abc"),
        ("A=abc", "abc"),
        ('A="abc', '"abc'),
        ('A=""', ""),
    ],
)
def test_read_env_strips_matching_quotes(tmp_path, line, expected):
    from scripts import dev

    write(tmp_path, ".env", line + "\n")
    assert dev.read_env(tmp_path / ".env") == {"A": expected}


def test_local_environment_ignores_shell_and_env_file_redirects(tmp_path, monkeypatch):
    """DB 이름·포트·비밀번호는 .env만, 주소와 계정은 항상 로컬 값이다."""
    from scripts import dev

    write(
        tmp_path,
        ".env",
        "KINO_DB_PORT=6000\nKINO_DB_HOST=db.example.com\nKINO_DB_APP_PASSWORD=mine\nOTHER=1\n",
    )
    monkeypatch.setattr(dev, "ROOT", tmp_path)
    for name in ("KINO_DB_HOST", "KINO_DB_PORT", "KINO_DB_APP_USER", "PGHOSTADDR", "PGSERVICE"):
        monkeypatch.setenv(name, "203.0.113.9")
    environ = dev.local_environment("KINO_DB_APP_PASSWORD", database="kino_test")
    assert not [name for name in environ if name.startswith("PG")]
    assert "OTHER" not in environ or environ["OTHER"] == dev.os.environ.get("OTHER")
    assert {k: v for k, v in environ.items() if k.startswith("KINO_DB_")} == {
        "KINO_DB_HOST": "127.0.0.1",
        "KINO_DB_PORT": "6000",
        "KINO_DB_NAME": "kino_test",
        "KINO_DB_USER": "kino",
        "KINO_DB_APP_USER": "kino_app",
        "KINO_DB_MIGRATOR_USER": "kino_migrator",
        "KINO_DB_APP_PASSWORD": "mine",
    }


@pytest.mark.parametrize("published", ["", "0.0.0.0:6000", "127.0.0.1:6001"])
def test_port_not_served_by_the_local_container_is_rejected(published):
    from scripts import dev

    with pytest.raises(RuntimeError, match="local DB container"):
        dev.require_local_container({"KINO_DB_PORT": "6000"}, published)
    dev.require_local_container({"KINO_DB_PORT": "6000"}, "127.0.0.1:6000\n")


def test_test_database_must_differ_from_dev_database(tmp_path):
    from scripts import dev

    write(tmp_path, ".env", f"KINO_DB_NAME={dev.TEST_DB}\n")
    with pytest.raises(RuntimeError):
        dev.require_separate_test_db(dev.db_settings(tmp_path))


def test_db_url_is_masked(tmp_path):
    from scripts import dev

    write(tmp_path, ".env", "KINO_DB_PASSWORD=hidden\nKINO_DB_PORT=6000\n")
    url = dev.masked_url(dev.db_settings(tmp_path))
    assert url == "postgresql://kino:***@127.0.0.1:6000/kino_dev"


def test_tdd_module_with_code_needs_tests(tmp_path):
    core(tmp_path, "orders/domain/pricing.py", "def total(items):\n    return sum(items)\n")
    errors = tdd_errors(tmp_path, RULES)
    assert len(errors) == 1 and "orders" in errors[0] and "test-writing" in errors[0]


def test_tdd_module_with_tests_passes(tmp_path):
    core(tmp_path, "orders/domain/pricing.py", "def total(items):\n    return sum(items)\n")
    write(
        tmp_path, RULES["tdd"]["test_root"] + "/orders/test_pricing.py", "def test_x():\n    pass\n"
    )
    assert tdd_errors(tmp_path, RULES) == []


def test_tdd_ignores_empty_package_markers(tmp_path):
    core(tmp_path, "inventory/__init__.py", "")
    core(tmp_path, "orders/__init__.py", '"""Orders."""\nfrom .public import x\n__all__ = ["x"]\n')
    assert tdd_errors(tmp_path, RULES) == []


def test_tdd_counts_code_inside_package_init(tmp_path):
    core(tmp_path, "orders/domain/__init__.py", "def total(items):\n    return sum(items)\n")
    assert [e for e in tdd_errors(tmp_path, RULES) if "orders" in e]


def test_tdd_tests_for_other_module_do_not_count(tmp_path):
    core(tmp_path, "inventory/domain/stock.py", "LIMIT = 1\n")
    write(
        tmp_path, RULES["tdd"]["test_root"] + "/orders/test_pricing.py", "def test_x():\n    pass\n"
    )
    assert [e for e in tdd_errors(tmp_path, RULES) if "inventory" in e]


def test_repository_meets_tdd_rule():
    assert tdd_errors(ROOT, RULES) == []
