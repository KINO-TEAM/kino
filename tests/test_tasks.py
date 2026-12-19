"""Check task selection against a private, local Git remote."""

import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def run(cwd, *args, success=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_AUTHOR_NAME="Test",
        GIT_AUTHOR_EMAIL="test@example.invalid",
        GIT_COMMITTER_NAME="Test",
        GIT_COMMITTER_EMAIL="test@example.invalid",
    )
    proc = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=env)
    if success is None:
        return proc.returncode
    assert (proc.returncode == 0) == success, proc.stdout + proc.stderr
    return proc.stdout + proc.stderr


def cli(path, *args, **kwargs):
    return run(path, sys.executable, "scripts/tasks.py", *args, **kwargs)


def task(key="TEST-01", owner="현석", needs=(), priority="P1", hold=""):
    return dict(
        id=key,
        title="메뉴 목록",
        owner=owner,
        depends_on=list(needs),
        priority=priority,
        milestone="M1",
        scope=["apps/web"],
        accept="새로 열어도 보임",
        failure="교차 거부",
        verify=["./kino check"],
        rollback="기능 PR 되돌리기",
        hold=hold,
    )


@pytest.fixture
def repo(tmp_path):
    remote = tmp_path / "origin.git"
    run(tmp_path, "git", "init", "--bare", "-b", "main", str(remote))
    work = tmp_path / "one"
    run(tmp_path, "git", "clone", str(remote), str(work))
    (work / "scripts").mkdir()
    shutil.copy(ROOT / "scripts/tasks.py", work / "scripts")
    (work / "tasks").mkdir()
    rows = [
        task(),
        task("TEST-02", "성근", priority="P0"),
        task("TEST-03", needs=["TEST-01"], priority="P0"),
        task("TEST-04", priority="P0", hold="D02"),
    ]
    (work / "tasks/backlog.json").write_text(json.dumps(rows))
    run(work, "git", "add", ".")
    run(work, "git", "commit", "-m", "init")
    run(work, "git", "push", "origin", "main")
    return work


def test_current_plan_and_board():
    run(ROOT, "./kino", "tasks", "check")
    board = run(ROOT, "./kino", "tasks", "board", "--preview")
    for row in json.loads((ROOT / "tasks/backlog.json").read_text()):
        assert row["id"] in board


def test_simultaneous_claim(repo):
    other = repo.parent / "two"
    run(repo, "git", "clone", str(repo.parent / "origin.git"), str(other))
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(
            pool.map(
                lambda path: cli(path, "claim", "현석", "TEST-01", success=None), [repo, other]
            )
        )
    assert codes.count(0) == 1
    winner = [repo, other][codes.index(0)]
    assert (
        run(winner, "git", "rev-parse", "HEAD").strip()
        == run(repo, "git", "ls-remote", "origin", "refs/heads/feat/kino-test-01").split()[0]
    )


def test_second_owner_and_reviewer(repo):
    cli(repo, "claim", "성근", "TEST-02")
    cli(
        repo,
        "record",
        "TEST-02",
        "--tool",
        "claude",
        "--result",
        "검증",
        "--checks",
        "테스트",
        "--remaining",
        "없음",
    )
    assert "독립 리뷰 Codex" in cli(repo, "handoff", "TEST-02")
    cli(repo, "check", "--pr=feat/kino-test-01", success=False)


def test_reserve_once_and_unlock_on_main_only(repo):
    other = repo.parent / "two"
    run(repo, "git", "clone", str(repo.parent / "origin.git"), str(other))
    assert "TEST-01" in cli(repo, "next", "현석")
    cli(repo, "claim", "성근", "TEST-01", success=False)
    cli(repo, "claim", "현석", "TEST-03", success=False)
    cli(repo, "claim", "현석", "TEST-01")
    cli(other, "claim", "현석", "TEST-01", success=False)
    assert "TEST-02" in cli(other, "next", "성근")
    cli(repo, "check", "--pr", "feat/kino-test-01", success=False)
    cli(
        repo,
        "record",
        "TEST-01",
        "--tool",
        "codex",
        "--result",
        "가짜 메뉴 확인",
        "--checks",
        "./kino check 통과",
        "--remaining",
        "실매장 미검증",
    )
    cli(repo, "check", "--pr", "feat/kino-test-01")
    assert "Claude Code" in cli(repo, "handoff", "TEST-01")
    run(repo, "git", "add", "tasks")
    run(repo, "git", "commit", "-m", "work")
    run(repo, "git", "push", "origin", "HEAD")
    assert "TEST-03 M1 P0 현석 대기 TEST-01" in cli(other, "board")
    assert "TEST-03" not in cli(other, "next", "현석")
    run(other, "git", "pull", "--ff-only", "origin", "feat/kino-test-01")
    run(other, "git", "push", "origin", "main")
    assert "TEST-03" in cli(other, "next", "현석")


def test_claim_refuses_stale_main_and_dirty_checkout(repo):
    (repo / "tasks/backlog.json").write_text("[]")
    cli(repo, "claim", "현석", "TEST-01", success=False)
    run(repo, "git", "restore", "tasks")
    run(repo, "git", "commit", "--allow-empty", "-m", "ahead")
    cli(repo, "board", success=False)
    cli(repo, "claim", "현석", "TEST-01", success=False)
    assert not run(repo, "git", "ls-remote", "origin", "refs/heads/feat/kino-test-01")


@pytest.mark.parametrize(
    "problem", ["duplicate", "missing", "cycle", "owner", "proof", "hold", "issue"]
)
def test_plan_rejects_invalid_state(repo, problem):
    path = repo / "tasks/backlog.json"
    data = json.loads(path.read_text())
    if problem == "duplicate":
        data.append(task())
    if problem == "missing":
        data[0]["depends_on"] = ["NONE-01"]
    if problem == "cycle":
        data[0]["depends_on"] = ["TEST-03"]
    if problem == "owner":
        data[0]["owner"] = "미정"
    if problem == "proof":
        data[0]["accept"] = " "
    if problem == "issue":
        data[0]["issue"] = data[1]["issue"] = 39
    if problem == "hold":
        data[0]["hold"] = None
    path.write_text(json.dumps(data))
    cli(repo, "check", success=False)


def test_proof_must_be_new_and_limited_to_one_matching_branch(repo):
    cli(repo, "claim", "현석", "TEST-01")
    cli(
        repo,
        "record",
        "TEST-01",
        "--tool",
        "codex",
        "--result",
        "검증",
        "--checks",
        "통과",
        "--remaining",
        "없음",
    )
    cli(repo, "check", "--pr=feat/kino-test-01")
    cli(repo, "check", "--pr=docs/wrong", success=False)
    folder = repo / "tasks/completed"
    first = json.loads((folder / "TEST-01.json").read_text())
    extra = folder / "TEST-03.json"
    extra.write_text(json.dumps(dict(first, id="TEST-03")))
    cli(repo, "check", "--pr=feat/kino-test-01", success=False)
    extra.unlink()
    run(repo, "git", "add", "tasks")
    run(repo, "git", "commit", "-m", "one")
    base = run(repo, "git", "rev-parse", "HEAD").strip()
    cli(repo, "check", "--pr=feat/kino-test-01", "--base", base, success=False)
    cli(repo, "check", "--pr=docs/ok", "--base", base)
    (folder / "TEST-01.json").write_text(json.dumps(dict(first, status="blocked")))
    cli(repo, "check", success=False)


def test_waiting_and_held_records_rejected(repo):
    assert "알 수 없는 작업" in cli(repo, "show", "NONE-01", success=False)
    for key in ("TEST-03", "TEST-04"):
        run(repo, "git", "switch", "-c", "feat/kino-" + key.lower())
        assert "보류" in cli(
            repo,
            "record",
            key,
            "--tool",
            "codex",
            "--result",
            "x",
            "--checks",
            "y",
            "--remaining",
            "z",
            success=False,
        )


def test_implementation_cannot_change_plan_or_previous_proofs(repo):
    cli(repo, "claim", "현석", "TEST-01")
    cli(
        repo,
        "record",
        "TEST-01",
        "--tool",
        "codex",
        "--result",
        "검증",
        "--checks",
        "통과",
        "--remaining",
        "없음",
    )
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    rows[3]["hold"] = ""
    path.write_text(json.dumps(rows))
    cli(repo, "check", "--pr=feat/kino-test-01", success=False)
    run(repo, "git", "restore", "tasks/backlog.json")
    run(repo, "git", "add", "tasks")
    run(repo, "git", "commit", "-m", "first")
    base = run(repo, "git", "rev-parse", "HEAD").strip()
    proof = repo / "tasks/completed/TEST-01.json"
    proof.write_text(proof.read_text().replace("검증", "변경"))
    assert "기존 완료" in cli(repo, "check", "--pr=docs/changes", "--base", base)
    proof.unlink()
    assert "기존 완료" in cli(repo, "check", "--pr=docs/changes", "--base", base)


def test_plan_change_flags_decisions_for_review(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    rows[3]["hold"] = ""
    path.write_text(json.dumps(rows))
    assert "TEST-04" in cli(repo, "check", "--pr=docs/plan")
