"""Guards run without a daemon. The live cleanup checks use run.py."""

import pytest

from tests.experiments.db.run import ROOT, check_endpoint, reject_targets, require_owned


@pytest.mark.parametrize(
    "name",
    [
        "KINO_DB_HOST",
        "KINO_DB_NAME",
        "KINO_DB_PORT",
        "DATABASE_URL",
        "PGHOSTADDR",
        "PGSERVICE",
        "DOCKER_HOST",
        "DOCKER_CONTEXT",
    ],
)
def test_no_explicit_target(name):
    with pytest.raises(ValueError):
        reject_targets({name: "existing"})


@pytest.mark.parametrize("endpoint", ["ssh://host", "tcp://127.0.0.1:2375", "unix://host/path"])
def test_only_local_socket(endpoint):
    with pytest.raises(ValueError):
        check_endpoint(endpoint)


def test_cleanup_needs_exact_container_and_run_id():
    info = {"Id": "a" * 64, "Config": {"Labels": {"kino.data01": "owned"}}}
    require_owned(info, "a" * 64, "owned")
    with pytest.raises(ValueError):
        require_owned(info, "b" * 64, "owned")
    with pytest.raises(ValueError):
        require_owned(info, "a" * 64, "other")


@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP", "SIGINT"])
def test_cancellation_allows_cleanup_without_starting_replay(name):
    import signal
    import subprocess
    import sys

    probe = """
import os, signal, sys
from contextlib import contextmanager
from tests.experiments.db import run

signum = getattr(signal, sys.argv.pop())

@contextmanager
def simulated(pending):
    try:
        os.kill(os.getpid(), signum)
        yield {}
    finally:
        print('cleaned')

def unexpected(*args, **kwargs):
    raise AssertionError("started after cancellation")

run.isolated = simulated
run.run_child = unexpected
run.main()
"""
    result = subprocess.run(
        [sys.executable, "-c", probe, name], cwd=ROOT, timeout=8, text=True, capture_output=True
    )
    assert result.stdout.strip() == "cleaned"
    assert result.returncode == 128 + getattr(signal, name)


def test_running_child_is_reaped_on_cancellation(monkeypatch):
    import os
    import signal
    import subprocess
    import sys

    from tests.experiments.db import run

    pending = []
    children = []
    spawn = subprocess.Popen

    def cancel_after_spawn(*args, **kwargs):
        child = spawn(*args, **kwargs)
        children.append(child)
        pending.append(signal.SIGTERM)
        return child

    monkeypatch.setattr(subprocess, "Popen", cancel_after_spawn)
    with pytest.raises(SystemExit) as caught:
        run.run_child([sys.executable, "-c", "import time;time.sleep(5)"], os.environ, pending)
    assert caught.value.code == 143
    assert children[0].returncode == -signal.SIGTERM
