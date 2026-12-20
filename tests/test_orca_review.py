import sys

import pytest

from harness import orca_review as loop


def test_wake_once_per_orca_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(loop, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(loop, "config", dict(repo="kino::"))
    runtime = dict(reachable=True, runtimeId="one")
    started = []

    def api(*args):
        if args == ("status",):
            return {"app": {"running": True}, "runtime": runtime}
        if args == ("worktree", "list"):
            return {
                "worktrees": [
                    dict(id=x, hostId="local", isMainWorktree=True) for x in ["other::a", "kino::b"]
                ]
            }
        started.append(args)

    monkeypatch.setattr(loop, "api", api)
    loop.wake()
    loop.wake()
    assert len(started) == 1 and "id:kino::b" in started[0]
    runtime["runtimeId"] = "two"
    loop.wake()
    assert len(started) == 2
    runtime["runtimeId"] = "three"
    monkeypatch.setattr(loop, "running", lambda: True)
    loop.wake()
    assert len(started) == 2


def test_linked_worktree_isolation(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    loop.git(root, "init", "-q")
    loop.git(root, "remote", "add", "origin", "git@github.com:KINO-TEAM/kino.git")
    loop.git(
        root,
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
    monkeypatch.setattr(loop, "config", dict(common=str(root / ".git")))
    other = tmp_path / "new tree"
    loop.git(root, "worktree", "add", "--detach", str(other))
    (other / "notes").write_text("private")
    base = loop.snap(other)
    (other / "sample.py").write_text("x=2")
    diff, paths = loop.patch(other, base)
    assert "private" not in diff and paths == {"sample.py"}
    (other / ".env").write_text("private")
    with pytest.raises(ValueError):
        loop.patch(other, base)
    loop.git(root, "remote", "set-url", "origin", "https://other.invalid/KINO-TEAM/kino")
    with pytest.raises(ValueError):
        loop.snap(other)


def test_fix_and_recheck(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tree = "repo::" + str(tmp_path)
    agent = dict(orcaSessionId="chat", state="done", worktreeId=tree, updatedAt=1)
    monkeypatch.setattr(loop, "config", dict(repo="repo::"))
    monkeypatch.setattr(loop, "state", dict(jobs={}, start=0, bases={tree: {"head": "a"}}))
    monkeypatch.setattr(loop, "agents", lambda: [agent])
    sent = ["ordinary"]
    monkeypatch.setattr(loop, "latest", lambda _: sent[-1])
    monkeypatch.setattr(loop, "orca", lambda *args: sent.append(args[-1]))
    monkeypatch.setattr(loop, "patch", lambda *_: (str(agent["updatedAt"]), {"a"}))
    issue = dict(level="P1", line=1, path="a", detail="bug")
    results = iter([[issue], []])
    monkeypatch.setattr(loop, "review", lambda _: next(results))
    loop.process(agent)
    assert sent == ["ordinary"]
    sent.append("[자동검증] task")
    agent["updatedAt"] = 2
    loop.process(agent)
    assert "FIX 1/3" in sent[-1]
    agent["updatedAt"] = 3
    loop.process(agent)
    loop.process(agent)
    assert len(sent) == 4 and "PASS 1/3" in sent[-1]
    s = dict(round=0, seen=[])
    assert loop.decide([issue], {"a"}, s) == "FIX"
    assert loop.decide([issue], {"a"}, s).startswith("STOP")
    assert loop.decide([dict(issue, level="P0")], {"a"}, s) == "STOP P0"
    s.update(round=3, seen=[])
    assert loop.decide([issue], {"a"}, s).startswith("STOP")
