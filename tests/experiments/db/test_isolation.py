"""Guards run without a daemon. The live cleanup checks use run.py."""

import pytest

from tests.experiments.db.run import check_endpoint, reject_targets, require_owned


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


@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP"])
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
def simulated():
    try:
        os.kill(os.getpid(), signum)
        yield {}
    finally:
        print('cleaned')

def unexpected(*args, **kwargs):
    raise AssertionError("started after cancellation")

run.isolated = simulated
run.subprocess.run = unexpected
run.main()
"""
    result = subprocess.run([sys.executable, "-c", probe, name], text=True, capture_output=True)
    assert result.stdout.strip() == "cleaned"
    assert result.returncode == 128 + getattr(signal, name)
