import json
import threading

import pytest

from harness import orca_review, parallel
from scripts import dev


def test_shared_hooks_installed_before_parallel_db(monkeypatch):
    events = []
    ready = threading.Barrier(2, timeout=5)

    def run(cmd, cwd, check):
        events.append((cwd, cmd[-1]))
        if cmd[-1] == "migrate":
            ready.wait()

    monkeypatch.setattr(parallel.sp, "run", run)
    parallel.prepare([{"path": "a"}, {"path": "b"}])
    assert events[:2] == [("a", "bootstrap"), ("b", "bootstrap")]
    assert sum(x == "seed" for _, x in events) == 2


def test_parallel_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr(dev, "COMPOSE", [])
    monkeypatch.setattr(dev, "API_PORT", "8000")
    assert not set(parallel.ports(1)) & set(parallel.ports(2))
    marker = {"slot": 2, "path": str(tmp_path), "project": "kino-lane-1234567890abcdef"}
    (tmp_path / ".env.lane").write_text(json.dumps(marker))
    with pytest.raises(RuntimeError):
        dev.configure_lane(tmp_path)
    (tmp_path / ".env").write_text("KINO_PARALLEL_SLOT=2\nKINO_DB_PORT=54331\n")
    dev.configure_lane(tmp_path)
    assert dev.API_PORT == "8002" and dev.COMPOSE == ["-p", marker["project"]]


def test_exclusive_paths_and_untracked_changes(tmp_path):
    parallel.check_scopes(["apps/web"], ["apps/web2"])
    for path in ("apps", "apps/web/src", "../other", "/tmp"):
        with pytest.raises(ValueError):
            parallel.check_scopes(["apps/web"], [path])
    parallel.git(tmp_path, "init", "-q")
    parallel.git(
        tmp_path,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--allow-empty",
        "-qm",
        "init",
    )
    lane = dict(path=str(tmp_path), scope=["owned"], base="HEAD")
    (tmp_path / "owned").write_text("yes")
    assert parallel.check(lane) == {"owned"}
    (tmp_path / "other").write_text("no")
    with pytest.raises(RuntimeError):
        parallel.check(lane)


def test_review_two_trees_concurrently(monkeypatch):
    ready = threading.Barrier(2, timeout=5)
    rows = [dict(agent="codex", state="working", worktreeId=x) for x in ("a", "b")]
    monkeypatch.setattr(orca_review, "agents", lambda: rows)
    monkeypatch.setattr(orca_review, "trees", lambda: [])
    monkeypatch.setattr(orca_review, "state", {})
    monkeypatch.setattr(orca_review, "process", lambda _: ready.wait())
    orca_review.tick()


def test_parallel_budget(monkeypatch, tmp_path):
    def run(cmd, cwd, env, check):
        assert env["VITEST_MAX_WORKERS"] == "2"
        assert check and cwd == tmp_path

    monkeypatch.setenv("VITEST_MAX_WORKERS", "36")
    monkeypatch.setattr(parallel.sp, "run", run)
    parallel.bounded_check(tmp_path, ["./kino", "check"])
