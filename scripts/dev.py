"""Portable, project-local tooling for development only. No production credentials."""

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"
os.environ["UV_PYTHON_INSTALL_DIR"] = str(TOOLS / "python")
os.environ["UV_PYTHON_PREFERENCE"] = "only-managed"
CONFIG = json.loads((ROOT / "harness/toolchain.json").read_text())
# The launcher only drives tools; tests use uv-managed Python from .python-version.
LAUNCHER_MIN_PYTHON = (3, 10)


WSL_GUIDE = "docs/development.md#windows-wsl2"


def platform_problems(
    platform: str, env: dict[str, str], kernel_release: str, root: str
) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Windows members work inside WSL2 Ubuntu only."""
    errors, warnings = [], []
    native = platform in {"win32", "cygwin", "msys"} or bool(env.get("MSYSTEM"))
    if native:
        errors.append(
            "Native Windows shell (PowerShell/Git Bash/MSYS) is not supported. "
            f"Open WSL2 Ubuntu and clone into the Linux home (~/), see {WSL_GUIDE}"
        )
        return errors, warnings
    release = kernel_release.lower()
    if "microsoft" not in release:
        return errors, warnings
    if "wsl2" not in release and "microsoft-standard" not in release:
        warnings.append(
            f"WSL1 detected; upgrade with `wsl --set-version <distro> 2`, see {WSL_GUIDE}"
        )
    if re.match(r"^/mnt/[a-zA-Z](/|$)", root):
        warnings.append(
            f"Repository is on the Windows drive ({root}). Clone it inside WSL (e.g. ~/kino): "
            f"/mnt/c is slow and breaks file permissions and watchers, see {WSL_GUIDE}"
        )
    return errors, warnings


def kernel_release() -> str:
    try:
        return Path("/proc/sys/kernel/osrelease").read_text()
    except OSError:
        return ""


def check_platform() -> list[str]:
    release = kernel_release()
    errors, warnings = platform_problems(sys.platform, dict(os.environ), release, str(ROOT))
    if errors:
        raise RuntimeError(" ".join(errors))
    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    return warnings


DOCKER_GUIDE = "docs/development.md#local-database-docker"
COMPOSE = ["docker", "compose", "--project-directory", str(ROOT), "-f", str(ROOT / "compose.yaml")]
DB_ACTIONS = ("up", "migrate", "test", "down", "reset", "status", "psql")
DB_DEFAULTS = {"KINO_DB_USER": "kino", "KINO_DB_NAME": "kino_dev", "KINO_DB_PORT": "54329"}
# Roles are created by scripts/db_roles.sql; the superuser KINO_DB_USER is for this script only.
ROLE_PASSWORDS = ("KINO_DB_MIGRATOR_PASSWORD", "KINO_DB_APP_PASSWORD")
LOCAL_TARGET = {
    "KINO_DB_HOST": "127.0.0.1",
    "KINO_DB_APP_USER": "kino_app",
    "KINO_DB_MIGRATOR_USER": "kino_migrator",
}
TEST_DB = "kino_test"
API_PORT = "8000"


def docker_hint(platform: str, kernel_release: str) -> str:
    if platform == "darwin":
        return f"Install and start Docker Desktop for Mac, see {DOCKER_GUIDE}"
    if "microsoft" in kernel_release.lower():
        return (
            "In WSL2 turn on Docker Desktop > Settings > Resources > WSL integration for this "
            f"distro, or install Docker Engine inside WSL, see {DOCKER_GUIDE}"
        )
    return f"Install Docker Engine with the Compose plugin, see {DOCKER_GUIDE}"


def probe(args: list[str]) -> tuple[int, str]:
    """Run a read-only command; a missing binary is exit code 127."""
    try:
        result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    return result.returncode, (result.stdout or result.stderr).strip()


def docker_problem(probe=probe) -> str | None:
    """Return why the local DB cannot run, or None when Docker and Compose v2 are usable."""
    if probe(["docker", "--version"])[0]:
        return "Docker CLI not found"
    if probe(["docker", "compose", "version"])[0]:
        return "Docker Compose v2 (`docker compose`) not available"
    if probe(["docker", "info", "--format", "{{.ServerVersion}}"])[0]:
        return "Docker daemon not running or not reachable (start Docker Desktop/Engine)"
    return None


def read_env(path: Path) -> dict[str, str]:
    values = {}
    if path.is_file():
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.lstrip().startswith("#"):
                value = value.strip()
                # Compose and dotenv drop matching quotes; keep the same value here.
                if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                    value = value[1:-1]
                values[key.strip()] = value
    return values


def ensure_env(root: Path, token=secrets.token_urlsafe) -> list[str]:
    """Fill empty *_PASSWORD names from .env.example with random local values.

    Creates .env when missing. Existing lines are never changed, only appended to.
    Returns the generated names.
    """
    env = root / ".env"
    example = root / ".env.example"
    current = read_env(env)
    missing = [
        name for name in read_env(example) if name.endswith("_PASSWORD") and not current.get(name)
    ]
    if not missing:
        return []
    if env.exists():
        text = env.read_text()
        # A later line wins over an empty earlier one, for this parser, Compose and dotenv.
        text += "" if not text or text.endswith("\n") else "\n"
        text += "".join(f"{name}={token(24)}\n" for name in missing)
    else:
        lines = []
        for line in example.read_text().splitlines():
            name = line.partition("=")[0]
            lines.append(f"{name}={token(24)}" if name in missing else line)
        text = "\n".join(lines) + "\n"
        env.touch(mode=0o600)
    env.write_text(text)
    return missing


def db_settings(root: Path) -> dict[str, str]:
    return {**DB_DEFAULTS, **{k: v for k, v in read_env(root / ".env").items() if v}}


def masked_url(settings: dict[str, str]) -> str:
    return (
        f"postgresql://{settings['KINO_DB_USER']}:***@127.0.0.1:"
        f"{settings['KINO_DB_PORT']}/{settings['KINO_DB_NAME']}"
    )


def local_environment(database: str | None = None) -> dict[str, str]:
    """Environment for every DB command: values from .env, address and roles always local.

    Exported KINO_DB_* and libpq PG* variables are dropped so they cannot redirect a command.
    """
    kept = {k: v for k, v in os.environ.items() if not k.startswith(("KINO_DB_", "PG"))}
    settings = {k: v for k, v in db_settings(ROOT).items() if k.startswith("KINO_DB_")}
    if database:
        settings["KINO_DB_NAME"] = database
    return {**kept, **settings, **LOCAL_TARGET}


def require_local_container(settings: dict[str, str], published: str) -> None:
    """The port Alembic will use must be the one published by this repository's container."""
    if published.strip() != f"127.0.0.1:{settings['KINO_DB_PORT']}":
        raise RuntimeError(
            f"Port {settings['KINO_DB_PORT']} is not served by the local DB container "
            f"(published: {published.strip() or 'none'}); run ./kino db up"
        )


def admin_psql(database: str, *args: str) -> list[str]:
    """psql inside the DB container as the local superuser; never used by the app or Alembic."""
    names = [flag for name in ROLE_PASSWORDS for flag in ("--env", name)]
    shell = 'db="$1"; shift; exec psql -X -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$db" "$@"'
    return [*COMPOSE, "exec", "-T", *names, "db", "sh", "-c", shell, "sh", database, *args]


def apply_roles(database: str) -> None:
    """Create or update the migrator/app roles. Safe to repeat; passwords go through env only."""
    sql = (ROOT / "scripts/db_roles.sql").read_text()
    run(admin_psql(database, "-f", "-"), env=local_environment(), stdin=sql)


def migrate(database: str) -> None:
    run([*uv(), "run", "--locked", "alembic", "upgrade", "head"], env=local_environment(database))
    run([*uv(), "run", "--locked", "alembic", "current"], env=local_environment(database))


def require_separate_test_db(settings: dict[str, str]) -> None:
    if settings["KINO_DB_NAME"] == TEST_DB:
        raise RuntimeError(f"KINO_DB_NAME must not be {TEST_DB}; db test recreates that database")


def start_database() -> None:
    settings = db_settings(ROOT)
    run([*COMPOSE, "up", "--detach", "--wait", "db"], env=local_environment())
    published = subprocess.check_output(
        [*COMPOSE, "port", "db", "5432"], cwd=ROOT, env=local_environment(), text=True
    )
    require_local_container(settings, published)
    apply_roles(settings["KINO_DB_NAME"])


def database(action: str, confirmed: bool, platform: str, kernel_release: str) -> None:
    problem = docker_problem()
    if problem:
        raise RuntimeError(f"{problem}. {docker_hint(platform, kernel_release)}")
    if action == "reset" and not confirmed:
        raise RuntimeError("reset deletes all local DB data; rerun with --yes")
    if action in {"migrate", "test", "reset"}:
        ensure_tools()
    if action in {"up", "migrate", "test", "reset"}:
        generated = ensure_env(ROOT)
        if generated:
            print(f"Generated random local values in .env (not committed): {', '.join(generated)}")
    if not (ROOT / ".env").is_file():
        raise RuntimeError("Missing .env; run ./kino db up first")
    settings = db_settings(ROOT)
    if action == "up":
        start_database()
        print(f"DB ready: {masked_url(settings)} (password in .env)")
        print("Apply migrations with ./kino db migrate.")
    elif action == "migrate":
        start_database()
        migrate(settings["KINO_DB_NAME"])
    elif action == "test":
        require_separate_test_db(settings)
        start_database()
        for sql in (
            f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)",
            f"CREATE DATABASE {TEST_DB}",
        ):
            run(admin_psql(settings["KINO_DB_NAME"], "-c", sql), env=local_environment())
        apply_roles(TEST_DB)
        run(
            [*uv(), "run", "--locked", "pytest", "-q", "-m", "integration"],
            env=local_environment(TEST_DB),
        )
        print(
            f"PASS: integration tests on {TEST_DB}. "
            f"Data in {settings['KINO_DB_NAME']} was not changed."
        )
    elif action == "down":
        run([*COMPOSE, "down"], env=local_environment())
        print("DB stopped; data volume kept. Use ./kino db reset --yes to wipe it.")
    elif action == "reset":
        run([*COMPOSE, "down", "--volumes"], env=local_environment())
        start_database()
        migrate(settings["KINO_DB_NAME"])
        print(f"DB recreated and migrated: {masked_url(settings)}. No seed yet.")
    elif action == "status":
        run([*COMPOSE, "ps", "--all", "db"], env=local_environment())
    elif action == "psql":
        shell = 'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
        run([*COMPOSE, "exec", "db", "sh", "-c", shell], env=local_environment())


def run(args: list[str], env: dict[str, str] | None = None, stdin: str | None = None) -> None:
    """Print and run a command. Values in env/stdin are not printed."""
    print("+ " + " ".join(args), flush=True)
    subprocess.run(args, cwd=ROOT, check=True, env=env, input=stdin, text=True)


def require_runtime() -> None:
    if sys.version_info < LAUNCHER_MIN_PYTHON:
        minimum = ".".join(map(str, LAUNCHER_MIN_PYTHON))
        raise RuntimeError(
            f"Launcher needs Python {minimum}+; found {sys.version.split()[0]}. "
            "Set KINO_PYTHON to a newer interpreter."
        )
    for tool in ("node", "npm", "git"):
        if not shutil.which(tool):
            raise RuntimeError(f"Missing prerequisite: {tool}")
    version = subprocess.check_output(["node", "--version"], text=True).strip()
    if int(version.lstrip("v").split(".")[0]) != CONFIG["nodeMajor"]:
        raise RuntimeError(f"Node {CONFIG['nodeMajor']} required; found {version}")


def uv() -> list[str]:
    return [str(TOOLS / "uv/bin/uv")]


def pnpm() -> list[str]:
    return ["node", str(TOOLS / "pnpm/node_modules/pnpm/bin/pnpm.cjs")]


def ensure_tools() -> None:
    missing = [p for p in (Path(uv()[0]), Path(pnpm()[1])) if not p.exists()]
    if missing:
        raise RuntimeError("Run ./kino bootstrap first: local uv/pnpm missing")
    for command, expected in ((uv(), CONFIG["uv"]), (pnpm(), CONFIG["pnpm"])):
        output = subprocess.check_output([*command, "--version"], text=True)
        match = re.search(r"\b\d+\.\d+\.\d+\b", output)
        actual = match.group(0) if match else output.strip()
        if actual != expected:
            raise RuntimeError(f"Tool version mismatch: {actual} != {expected}; run bootstrap")


def bootstrap() -> None:
    TOOLS.mkdir(exist_ok=True)
    # Isolated pip target; never changes the user's Python installation or shell profiles.
    run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--upgrade",
            "--target",
            str(TOOLS / "uv"),
            f"uv=={CONFIG['uv']}",
        ]
    )
    run(
        [
            "npm",
            "install",
            "--prefix",
            str(TOOLS / "pnpm"),
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            f"pnpm@{CONFIG['pnpm']}",
        ]
    )
    ensure_tools()
    run([*uv(), "python", "install", CONFIG["python"], "--no-bin"])
    sync()
    install_hooks()


HOOKS_PATH = ".githooks"


def install_hooks() -> None:
    """Repository-local Git setting only; the pre-commit hook blocks staged secrets."""
    run(["git", "config", "core.hooksPath", HOOKS_PATH])


def hooks_installed() -> bool:
    result = subprocess.run(
        ["git", "config", "--get", "core.hooksPath"], cwd=ROOT, capture_output=True, text=True
    )
    return result.stdout.strip() == HOOKS_PATH


def sync() -> None:
    for name in ("uv.lock", "pnpm-lock.yaml"):
        if not (ROOT / name).is_file():
            raise RuntimeError(f"Missing {name}; maintainer must generate and review lockfiles")
    run([*uv(), "sync", "--locked"])
    run([*pnpm(), "install", "--frozen-lockfile", "--ignore-scripts"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["bootstrap", "doctor", "check", "format", "db", "api"])
    parser.add_argument(
        "action", nargs="?", choices=DB_ACTIONS, help="db only: local development PostgreSQL"
    )
    parser.add_argument("--yes", action="store_true", help="db reset: confirm wiping local data")
    args = parser.parse_args()
    if (args.command == "db") != bool(args.action):
        parser.error(
            "use `./kino db {" + ",".join(DB_ACTIONS) + "}`; other commands take no action"
        )
    warnings = check_platform()
    if args.command == "db":
        database(args.action, args.yes, sys.platform, kernel_release())
        return
    require_runtime()
    if args.command == "bootstrap":
        bootstrap()
        return
    ensure_tools()
    if args.command == "api":
        app = ["uvicorn", "--factory", "core_api.main:create_app"]
        address = ["--host", "127.0.0.1", "--port", API_PORT]
        # Watching the whole repository also polls .tools and .venv and burns CPU.
        reload = ["--reload", "--reload-dir", "apps", "--reload-dir", "packages"]
        run([*uv(), "run", "--locked", *app, *address, *reload], env=local_environment())
        return
    if args.command == "doctor":
        print(f"Repository: {ROOT}")
        print(f"Launcher Python: {sys.version.split()[0]}")
        print(f"Project Python (uv-managed): {CONFIG['python']}")
        run(["node", "--version"])
        run([*uv(), "--version"])
        run([*pnpm(), "--version"])
        run(["git", "rev-parse", "--show-toplevel"])
        for name in ("uv.lock", "pnpm-lock.yaml"):
            if not (ROOT / name).is_file():
                raise RuntimeError(f"Missing {name}")
        if not hooks_installed():
            message = "Secret-scan pre-commit hook not installed; run ./kino bootstrap"
            print(f"WARNING: {message}", file=sys.stderr)
            warnings.append(message)
        problem = docker_problem()
        if problem:
            # Docker is only needed for the local DB; harness checks run without it.
            message = f"{problem}. {docker_hint(sys.platform, kernel_release())}"
            print(f"WARNING: {message}", file=sys.stderr)
            warnings.append(message)
        else:
            run(["docker", "--version"])
            run(["docker", "compose", "version"])
        if warnings:
            print(f"OK with {len(warnings)} warning(s) above. DB schema not checked.")
            return
        print("OK: harness toolchain and Docker. DB schema not checked.")
        return
    if args.command == "format":
        run([*uv(), "run", "--locked", "ruff", "format", "."])
        run([*pnpm(), "run", "format"])
        return
    sync()
    for command in (
        ["ruff", "check", "."],
        ["ruff", "format", "--check", "."],
        ["pytest", "-q", "-m", "not integration"],
        ["python", "harness/check.py"],
        ["python", "harness/secret_scan.py", "--all"],
    ):
        run([*uv(), "run", "--locked", *command])
    run([*pnpm(), "run", "format:check"])
    print("PASS: static checks and tests without a DB. PostgreSQL tests: ./kino db test.")
    print("NOT tested here: DB integration, RLS, recovery.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
