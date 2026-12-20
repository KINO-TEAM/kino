"""Isolated Git and fake Orca/Claude/GitHub transports; never contact a real remote."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness import orchestrate as orch

git = orch.git


def feature():
    return dict(
        title="feat(pos): 표시",
        goal="표시",
        acceptance="보인다",
        rollback="revert",
        waves=[
            [dict(task="web", scope=["apps/web"]), dict(task="core", scope=["packages/core"])],
            [dict(task="docs", scope=["docs/guide"])],
        ],
    )


@pytest.mark.parametrize(
    "bad", ["apps", "apps/web/ui", "apps/../other", ".github", "/tmp", "docs/*"]
)
def test_reject_invalid_ownership(bad):
    plan = feature()
    plan["waves"][0][1]["scope"] = [bad]
    with pytest.raises((ValueError, RuntimeError)):
        orch.validate(plan)


@pytest.fixture
def run(tmp_path, monkeypatch):
    repo = tmp_path / "manager"
    repo.mkdir()
    monkeypatch.setattr(orch, "ROOT", repo)
    monkeypatch.setattr(orch.pair, "ROOT", repo)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Test")
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "config", "commit.gpgsign", "false")
    git(repo, "config", "core.hooksPath", str(tmp_path / "no-hooks"))
    (repo / "kino").write_text("#!/bin/sh\nexit 0\n")
    (repo / "kino").chmod(0o700)
    (repo / ".gitignore").write_text(".env*\n")
    git(repo, "add", "kino", ".gitignore")
    git(repo, "commit", "-qm", "base")
    git(repo, "init", "--bare", "-q", str(tmp_path / "upstream"))
    git(repo, "remote", "add", "origin", str(tmp_path / "upstream"))
    head = git(repo, "rev-parse", "HEAD")
    dest = tmp_path / "integration"
    branch = "feat/test"
    git(repo, "worktree", "add", "-b", branch, str(dest), head)
    monkeypatch.setattr(orch, "remote", lambda: head)
    monkeypatch.setattr(orch.reviewer, "trusted", orch.pair.common)
    monkeypatch.setattr(orch.reviewer, "config", {"common": str(orch.pair.common(repo))})
    monkeypatch.setattr(orch.time, "sleep", lambda _: None)
    monkeypatch.setattr(orch, "checks", lambda p, k: None)
    create = orch.pair.create

    def local(opts, base, slot, scope):
        return create(SimpleNamespace(name=opts.name, git=True), base, slot, scope)

    monkeypatch.setattr(orch.pair, "create", local)
    plan = feature()
    orch.validate(plan)
    data = dict(
        plan=plan,
        phase="next",
        index=0,
        branch=branch,
        base=head,
        head=head,
        dest=str(dest),
        history=[],
    )
    instance = orch.Run(tmp_path / "orch-test.json", data)
    chats = {}

    def orca(*args):
        if args[:2] == ("agent", "launch"):
            path = Path(args[args.index("--worktree") + 1].removeprefix("path:"))
            job = next(j for j in data["jobs"] if j["lane"]["path"] == str(path))
            name = job["task"]
            if name == "docs":
                assert (path / "apps/web/x.txt").read_text() == "fixed"
                assert (path / "packages/core/x.txt").exists()
            f = path / job["scope"][0] / "x.txt"
            f.parent.mkdir(parents=True)
            f.write_text(name)
            chats[name] = dict(file=f, prompt=args[-1], marker=job["marker"])
            return {"outcome": {"kind": "structured", "sessionId": name}}
        name = args[2].split(":")[-1]
        chat = chats[name]
        if args[1] == "send":
            chat["file"].write_text("fixed")
            chat["prompt"] = args[-1]
            return {}
        assert args[1] == "read"
        return dict(
            state="done",
            orcaSessionId=name,
            entries=[
                dict(role="user", text=chat["prompt"]),
                dict(role="assistant", text=chat["marker"]),
            ],
        )

    monkeypatch.setattr(orch.pair, "orca", orca)

    def review(diff, cwd):
        if diff.endswith("\nweb"):
            return [dict(level="P1", path="apps/web/x.txt", line=1, detail="bug")]
        return []

    monkeypatch.setattr(orch.reviewer, "review", review)
    return instance


def test_staged_handoff_correction_and_idempotent_publish(run, monkeypatch):
    run.execute()
    d = run.data
    assert d["phase"] == "verified" and d["history"][0][0]["round"] == 1
    assert not git(orch.ROOT, "ls-remote", "origin")
    with pytest.raises(RuntimeError):
        run.publish(d["base"], "stale")
    calls = []

    def gh(*args):
        calls.append(args)
        return "[]" if args[1] == "list" else "https://example.invalid/pull/1"

    monkeypatch.setattr(orch, "gh", gh)
    for _ in range(2):
        run.publish(d["head"], "verified fixture")
    assert [c[1] for c in calls] == ["list", "create"]
    assert git(orch.ROOT, "ls-remote", "origin").split()[0] == d["head"]
    assert json.loads(run.file.read_text())["phase"] == "published"


def test_failed_check_cannot_publish(run, monkeypatch):
    def fail(*args):
        raise RuntimeError("failed test")

    monkeypatch.setattr(orch, "checks", fail)
    with pytest.raises(RuntimeError, match="failed test"):
        run.execute()
    with pytest.raises(RuntimeError, match="verified SHA"):
        run.publish(run.data["head"], "ignored")
    assert not git(orch.ROOT, "ls-remote", "origin")


def test_p0_does_not_enter_integration(run, monkeypatch):
    monkeypatch.setattr(
        orch.reviewer,
        "review",
        lambda diff, cwd: [
            dict(
                level="P0",
                line=1,
                detail="stop",
                path=diff.split("New file ")[1].splitlines()[0],
            )
        ],
    )
    with pytest.raises(RuntimeError, match="STOP P0"):
        run.execute()
    assert git(run.dest, "rev-parse", "HEAD") == run.data["base"]


def test_stale_review_does_not_cross_boundary(run):
    run.start_wave()
    run.wait()
    job = run.data["jobs"][0]
    (Path(job["lane"]["path"]) / "apps/web/x.txt").write_text("new change")
    with pytest.raises(RuntimeError, match="Stale review"):
        run.combine()


def test_main_change_blocks_push(run, monkeypatch):
    run.execute()
    monkeypatch.setattr(orch, "remote", lambda: "new")
    with pytest.raises(RuntimeError, match="main advanced"):
        run.publish(run.data["head"], "test")
    assert not git(orch.ROOT, "ls-remote", "origin")


def test_pr_body_only_marks_executed_checks(run):
    run.execute()
    body = orch.pr_body(run.data, "로컬 검증 결과")
    assert [line for line in body.splitlines() if line.startswith("- [x]")] == [
        f"- [x] `./kino check` 통과 ({run.data['head']})",
        "- [x] `./kino db test` 통과 (하네스 로컬 DB 통합 테스트)",
    ]
    assert "- [ ] 미결정 정책을 임의로 확정하지 않음" in body
    assert "- [ ] 민감정보·운영 자격 증명 없음" in body
    assert "로컬 검증 결과" in body
