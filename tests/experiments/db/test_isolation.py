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
