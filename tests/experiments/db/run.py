"""Run DATA-01 with a fresh PostgreSQL 17 and an in-memory data directory only."""

import argparse
import json
import os
import secrets
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
LABEL = "kino.data01"
DATA = "/var/lib/postgresql/data"


def reject_targets(env):
    if any(
        name.startswith(("KINO_DB_", "PG"))
        or name in {"DATABASE_URL", "DOCKER_HOST", "DOCKER_CONTEXT"}
        for name in env
    ):
        raise ValueError("DATA-01 does not accept database or Docker target overrides")


def check_endpoint(endpoint):
    if not endpoint.startswith("unix:///"):
        raise ValueError("DATA-01 requires a local Docker socket")


def require_owned(info, cid, run_id):
    if info["Id"] != cid or info["Config"]["Labels"].get(LABEL) != run_id:
        raise ValueError("Refusing to operate on an unrelated container")


def output(*args):
    return subprocess.check_output(args, text=True, cwd=ROOT, timeout=20).strip()


@contextmanager
def isolated(pending):
    reject_targets(os.environ)
    endpoint = output(
        "docker", "context", "inspect", "--format", '{{ (index .Endpoints "docker").Host }}'
    )
    check_endpoint(endpoint)
    docker = ("docker", "--host", endpoint)
    run_id = uuid4().hex
    print(f"DATA-01 run={run_id}", flush=True)
    config = json.loads((ROOT / "harness/toolchain.json").read_text())
    if config["postgres"].split(".")[0] != "17":
        raise ValueError("Review the disposable PostgreSQL data directory before upgrading")
    image = f"postgres:{config['postgres']}-trixie"
    roles = {f"KINO_DB_{kind}_PASSWORD": secrets.token_urlsafe(32) for kind in ("MIGRATOR", "APP")}
    # A collision fails at create. Never look up a container for deletion by name.
    cid = None
    by_run = (*docker, "ps", "-aq", "--no-trunc", "--filter", f"label={LABEL}={run_id}")

    def inspect():
        data = json.loads(output(*docker, "container", "inspect", cid))[0]
        require_owned(data, cid, run_id)
        return data

    try:
        cid = subprocess.check_output(
            [
                *docker,
                "create",
                "--name",
                f"kino-data01-{run_id}",
                "--label",
                f"{LABEL}={run_id}",
                "--tmpfs",
                f"{DATA}:rw,size=512m",
                "-p",
                "127.0.0.1::5432",
                "-e",
                "POSTGRES_DB=kino_test",
                "-e",
                "POSTGRES_PASSWORD",
                image,
            ],
            env={**os.environ, "POSTGRES_PASSWORD": secrets.token_urlsafe(32)},
            text=True,
            timeout=120,
            start_new_session=True,
        ).strip()
        check_cancelled(pending)
        if DATA not in inspect()["HostConfig"]["Tmpfs"]:
            raise RuntimeError("Missing disposable data directory")
        output(*docker, "start", cid)
        info = inspect()
        if any(m["Type"] == "volume" for m in info["Mounts"]):
            raise RuntimeError("Unexpected persistent volume")
        [binding] = info["NetworkSettings"]["Ports"]["5432/tcp"]
        if binding["HostIp"] != "127.0.0.1":
            raise RuntimeError("Refusing non-loopback binding")
        for _ in range(90):
            check_cancelled(pending)
            if (
                subprocess.run(
                    [
                        *docker,
                        "exec",
                        cid,
                        "pg_isready",
                        "-q",
                        "-h",
                        "127.0.0.1",
                        "-U",
                        "postgres",
                        "-d",
                        "kino_test",
                    ],
                    timeout=5,
                ).returncode
                == 0
            ):
                break
            time.sleep(0.5)
        else:
            raise TimeoutError("PostgreSQL did not become ready")
        check_cancelled(pending)
        # Use the owned container's local socket to provision roles. No password arguments.
        with (ROOT / "scripts/db_roles.sql").open("rb") as sql:
            subprocess.run(
                [
                    *docker,
                    "exec",
                    "-i",
                    "-e",
                    "KINO_DB_MIGRATOR_PASSWORD",
                    "-e",
                    "KINO_DB_APP_PASSWORD",
                    cid,
                    "psql",
                    "-q",
                    "-X",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-U",
                    "postgres",
                    "-d",
                    "kino_test",
                ],
                env={**os.environ, **roles},
                stdin=sql,
                timeout=10,
                check=True,
            )
        yield {
            **roles,
            "KINO_DB_HOST": "127.0.0.1",
            "KINO_DB_PORT": binding["HostPort"],
            "KINO_DB_NAME": "kino_test",
            "KINO_DB_APP_USER": "kino_app",
            "KINO_DB_MIGRATOR_USER": "kino_migrator",
        }
    finally:
        original = sys.exception()
        try:
            if not cid:
                # An interrupted client can lose the create response. Reject ambiguous results.
                matches = output(*by_run).splitlines()
                if matches:
                    [cid] = matches
            if cid:
                inspect()
                output(*docker, "rm", "-fv", cid)
            if output(*by_run):
                raise RuntimeError("Run resources still present")
            print(f"DATA-01 cleaned={run_id}", flush=True)
        except Exception as error:
            if original is None:
                raise
            raise BaseExceptionGroup(
                f"DATA-01 replay and cleanup failed, run={run_id}", [original, error]
            ) from None


@contextmanager
def cancellation():
    # Never interrupt the interval between Docker creating a container and returning its ID.
    pending = []

    def defer(signum, frame):
        pending.append(signum)

    previous = {
        sig: signal.signal(sig, defer) for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)
    }
    try:
        yield pending
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    check_cancelled(pending)


def check_cancelled(pending):
    if pending:
        raise SystemExit(128 + pending[0])


def run_child(command, env, pending, timeout=120):
    check_cancelled(pending)
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, cwd=ROOT, env=env) as child:
        try:
            while child.poll() is None:
                check_cancelled(pending)
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(command, timeout)
                time.sleep(0.05)
            check_cancelled(pending)
            if child.returncode:
                raise subprocess.CalledProcessError(child.returncode, command)
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    child.kill()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fail-after-start", action="store_true")
    args = parser.parse_args()
    with cancellation() as pending, isolated(pending) as db:
        if pending:
            return
        if args.fail_after_start:
            raise SystemExit("DATA-01 injected failure")
        env = {k: v for k, v in os.environ.items() if k not in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS")}
        run_child(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-m",
                "integration",
                "tests/db01/test_data01.py",
            ],
            env={**env, **db},
            pending=pending,
        )


if __name__ == "__main__":
    main()
