"""./kino가 실제로 띄운 자식 프로세스가 받은 환경변수를 검사한다.

도구(uv, docker, node, git)만 환경을 기록하는 가짜 실행 파일로 바꾸고 launcher는 그대로 실행한다.
"""

import json
import os
import shutil
import subprocess
import sys

import pytest

from harness.check import ROOT

ADMIN, MIGRATOR, APP = (
    "KINO_DB_PASSWORD",
    "KINO_DB_MIGRATOR_PASSWORD",
    "KINO_DB_APP_PASSWORD",
)
DEV_AUTH = {"KINO_ENV", "KINO_DEV_AUTH_SECRET"}
INPUT = "KINO_DEV_INPUT_SECRET"
SENSITIVE = {INPUT, ADMIN, MIGRATOR, APP, *DEV_AUTH}

RECORDER = """#!{python}
import json, os, sys
name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
with open({log!r}, "a") as log:
    log.write(json.dumps({{"argv": [name, *args], "env": dict(os.environ)}}) + "\\n")
if "--version" in args:
    tool = "pnpm" if args[0].endswith("pnpm.cjs") else name
    print({{"uv": {uv!r}, "pnpm": {pnpm!r}, "node": "v{node}.0.0"}}.get(tool, "1.0.0"))
elif args[-3:] == ["port", "db", "5432"]:
    print("127.0.0.1:54329")
elif args[:2] == ["config", "--get"]:
    print(".githooks")
"""

# 실행한 명령 → 받아도 되는 민감한 이름. 앞에서부터 처음 맞는 것을 쓴다.
ALLOWED = {
    "api": ("scripts.dev_api:create_dev_app", {APP, INPUT, *DEV_AUTH}),
    "token": ("scripts/dev_token.py", DEV_AUTH),
    "alembic": (" alembic ", {MIGRATOR}),
    "db tests": ("pytest -q -m integration", {MIGRATOR, APP}),
    "roles": (f"--env {MIGRATOR} --env {APP} ", {ADMIN, MIGRATOR, APP}),
    "compose": ("docker compose --env-file /dev/null ", {ADMIN}),
}


def kind_of(argv: list[str]) -> str:
    line = " ".join(argv)
    return next((kind for kind, (marker, _) in ALLOWED.items() if marker in line), "other")


@pytest.fixture
def launch(tmp_path):
    """비밀값이 셸과 .env에 모두 있는 상태로 launcher를 실행하고 자식들의 기록을 준다."""
    for path in (
        "scripts/dev.py",
        "scripts/db_roles.sql",
        "harness/toolchain.json",
        "fixtures/seed/dev-access.sql",
        ".env.example",
        "compose.yaml",
        "uv.lock",
        "pnpm-lock.yaml",
    ):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / path, tmp_path / path)
    (tmp_path / ".env").write_text(
        "".join(f"{name}=file-{name}\n" for name in sorted(SENSITIVE)) + "KINO_DB_PORT=54329\n"
    )
    versions = json.loads((ROOT / "harness/toolchain.json").read_text())
    log = tmp_path / "children.jsonl"
    recorder = RECORDER.format(
        python=sys.executable,
        log=str(log),
        uv=versions["uv"],
        pnpm=versions["pnpm"],
        node=versions["nodeMajor"],
    )
    tools = tmp_path / ".tools"
    for path in ("uv/bin/uv", "pnpm/node_modules/pnpm/bin/pnpm.cjs", "bin/docker", "bin/node"):
        (tools / path).parent.mkdir(parents=True, exist_ok=True)
        (tools / path).write_text(recorder)
        (tools / path).chmod(0o755)
    for name in ("git", "npm"):
        shutil.copy(tools / "bin/node", tools / "bin" / name)

    def launch(*args: str, **extra: str) -> list[dict]:
        log.unlink(missing_ok=True)
        shell = {
            "PATH": f"{tools / 'bin'}{os.pathsep}/usr/bin{os.pathsep}/bin",
            "HOME": str(tmp_path),
            **{name: f"shell-{name}" for name in SENSITIVE},
            **extra,
        }
        command = [sys.executable, str(tmp_path / "scripts/dev.py"), *args]
        result = subprocess.run(command, env=shell, capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stderr
        assert "file-KINO" not in result.stdout + result.stderr
        return [json.loads(line) for line in log.read_text().splitlines()]

    return launch


@pytest.mark.parametrize(
    ("command", "expected_kinds"),
    [
        ("api", {"api"}),
        ("token owner", {"token"}),
        ("check", set()),
        ("format", set()),
        ("doctor", set()),
        ("db up", {"compose", "roles"}),
        ("db migrate", {"compose", "roles", "alembic"}),
        ("db test", {"compose", "roles", "db tests"}),
        ("db seed", {"compose", "roles"}),
        ("db reset --yes", {"compose", "roles", "alembic"}),
        ("db down", {"compose"}),
        ("db status", {"compose"}),
        ("db psql", {"compose"}),
    ],
)
def test_each_child_gets_only_the_credentials_it_needs(launch, command, expected_kinds):
    children = launch(*command.split())
    assert {kind_of(child["argv"]) for child in children} - {"other"} == expected_kinds
    for child in children:
        allowed = ALLOWED.get(kind_of(child["argv"]), ("", set()))[1]
        received = {name: child["env"][name] for name in SENSITIVE & set(child["env"])}
        # 값은 셸이 아니라 .env에서 온다. KINO_ENV만 launcher가 정한다.
        expected = {name: f"file-{name}" for name in allowed}
        if "KINO_ENV" in allowed:
            expected["KINO_ENV"] = "development"
        assert received == expected, child["argv"]


@pytest.mark.parametrize("command", ["api", "token owner", "check", "db migrate", "db test"])
def test_uv_cannot_load_the_env_file_again(launch, command):
    """uv run은 UV_ENV_FILE이 있으면 파일의 값을 자식에게 다시 넣는다."""
    children = launch(*command.split(), UV_ENV_FILE=".env")
    assert not [child["argv"] for child in children if "UV_ENV_FILE" in child["env"]]


def test_shell_cannot_redirect_database_commands(launch):
    redirects = {"PGHOSTADDR": "203.0.113.9", "PGSERVICE": "prod", "KINO_DB_HOST": "203.0.113.9"}
    for command in ("api", "db migrate", "db test"):
        for child in launch(*command.split(), **redirects):
            if kind_of(child["argv"]) in {"api", "alembic", "db tests"}:
                assert child["env"]["KINO_DB_HOST"] == "127.0.0.1"
                assert not [name for name in child["env"] if name.startswith("PG")]


def test_unrelated_variables_still_reach_the_tools(launch):
    """DB에 접속하지 않는 명령에서는 PG로 시작하는 남의 변수까지 지우지 않는다."""
    extra = {"PGDATA": "/data", "PG_CONFIG": "/usr/bin/pg_config", "KINO_PYTHON": "python3"}
    extra |= {"HTTPS_PROXY": "http://proxy", "DOCKER_HOST": "unix:///d.sock"}
    for child in launch("check", **extra):
        assert extra.items() <= child["env"].items()
    for child in launch("db", "up", **extra):
        assert child["env"]["DOCKER_HOST"] == extra["DOCKER_HOST"]


def test_old_development_env_gets_an_independent_persistent_input_key(tmp_path):
    from scripts import dev

    shutil.copy(ROOT / ".env.example", tmp_path)
    (tmp_path / ".env").write_text("KINO_DEV_AUTH_SECRET=existing\n")
    assert INPUT in dev.ensure_env(tmp_path)
    first = dev.read_env(tmp_path / ".env")[INPUT]
    assert len(first.encode()) >= 32
    assert INPUT not in dev.ensure_env(tmp_path)
    assert dev.read_env(tmp_path / ".env")[INPUT] == first
