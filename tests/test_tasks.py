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


def stage(repo, owner="현석", target="M1", *options):
    return json.loads(cli(repo, "milestone", owner, target, "--json", *options))


def test_stage_only_claims_in_scope_and_respects_existing_work(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    rows.append(dict(task("NEXT-01", priority="P0"), milestone="M2"))
    path.write_text(json.dumps(rows))
    run(repo, "git", "commit", "-am", "second stage")
    run(repo, "git", "push", "origin", "main")
    assert "NEXT-01" in cli(repo, "next", "현석")
    report = stage(repo)
    assert (report["state"], report["next"]) == ("ready", "TEST-01")
    assert report["team"] == {"done": 0, "total": 4}
    assert report["personal"] == {"done": 0, "total": 3}
    assert report["blocked"]["TEST-04"] == "보류 D02"
    assert stage(repo, "성근")["next"] == "TEST-02"
    cli(repo, "claim", "현석", "NEXT-01", "--milestone", "M1", success=False)
    cli(repo, "claim", "현석", "TEST-01", "--milestone", "M1")
    assert stage(repo)["state"] == "active"
    assert stage(repo, "현석", "M2")["state"] == "busy"
    assert stage(repo, "현석", "M2")["next"] is None
    assert stage(repo, "성근")["next"] == "TEST-02"
    cli(repo, "milestone", "현석", "M2", "--after", "TEST-01", success=False)
    cli(repo, "milestone", "성근", "M1", "--after", "TEST-01", success=False)


def test_stage_continues_from_main_without_touching_current_branch(repo):
    other = repo.parent / "other"
    run(repo, "git", "clone", str(repo.parent / "origin.git"), str(other))
    cli(repo, "claim", "현석", "TEST-01", "--milestone", "M1")
    cli(
        repo,
        "record",
        "TEST-01",
        "--tool",
        "codex",
        "--result",
        "ok",
        "--checks",
        "unit",
        "--remaining",
        "none",
    )
    assert "milestone 현석 M1 --after TEST-01" in cli(repo, "handoff", "TEST-01")
    run(repo, "git", "add", "tasks")
    run(repo, "git", "commit", "-m", "implement")
    run(repo, "git", "push", "origin", "HEAD")
    assert stage(repo, "현석", "M1", "--after", "TEST-01")["state"] == "pending"
    assert stage(other)["next"] is None
    assert stage(repo, "현석", "M1", "--preview")["preview"]
    run(other, "git", "fetch", "origin")
    run(other, "git", "merge", "--squash", "origin/feat/kino-test-01")
    run(other, "git", "commit", "-m", "merged first")
    run(other, "git", "push", "origin", "main")
    scratch = repo / "tasks/backlog.json"
    scratch.write_text("local edits")
    report = stage(repo, "현석", "M1", "--after", "TEST-01", "--wait", "1")
    assert report["next"] == "TEST-03" and report["personal"]["done"] == 1
    assert report["main"] == run(other, "git", "rev-parse", "HEAD").strip()
    assert scratch.read_text() == "local edits"
    assert run(repo, "git", "branch", "--show-current").strip() == "feat/kino-test-01"
    cli(repo, "claim", "현석", "TEST-03", "--milestone", "M1", success=False)
    cli(other, "claim", "현석", "TEST-03", "--milestone", "M1")
    assert stage(repo)["active"] == ["TEST-03"]


def test_stage_never_reclaims_a_missing_branch_on_resume(repo):
    cli(repo, "claim", "현석", "TEST-01")
    run(repo, "git", "push", "origin", "--delete", "feat/kino-test-01")
    out = stage(repo, "현석", "M1", "--after", "TEST-01")
    assert out["state"] == "missing" and out["next"] is None
    for options in [
        ("--wait", "2"),
        ("--after", "TEST-01", "--wait", "-1"),
        ("--preview", "--after", "TEST-01"),
    ]:
        cli(repo, "milestone", "현석", "M1", *options, success=False)
    cli(repo, "milestone", "현석", "M9", success=False)


def test_stage_distinguishes_policy_dependencies_and_team_completion(repo):
    path = repo / "tasks/backlog.json"
    rows = [task("MY-01", needs=["OTHER-01"]), task("OTHER-01", "성근")]
    path.write_text(json.dumps(rows))

    def preview(owner):
        return stage(repo, owner, "M1", "--preview")

    assert preview("현석")["state"] == "waiting"
    rows[0]["hold"] = "D13"
    path.write_text(json.dumps(rows))
    assert preview("현석")["state"] == "blocked"
    rows[0]["owner"] = "미정"
    path.write_text(json.dumps(rows))
    assert preview("현석")["state"] == "unassigned"
    folder = repo / "tasks/completed"
    folder.mkdir()
    for row in reversed(rows):
        row["owner"] = "현석" if row["id"] == "MY-01" else "성근"
        row["hold"] = ""
        path.write_text(json.dumps(rows))
        proof = dict(
            id=row["id"],
            owner=row["owner"],
            status="done",
            tool="claude",
            result="ok",
            checks="ok",
            remaining="none",
        )
        (folder / (row["id"] + ".json")).write_text(json.dumps(proof))
        if row["id"] == "OTHER-01":
            assert preview("성근")["state"] == "owner_done"
    assert preview("성근")["state"] == "complete"


def test_stage_names_the_indirect_policy_blocker(repo):
    path = repo / "tasks/backlog.json"
    path.write_text(
        json.dumps(
            [
                task("MY-01", needs=["MY-02"]),
                task("MY-02", needs=["PLAN-01"]),
                dict(task("PLAN-01", "미정", hold="D13"), milestone="M2"),
            ]
        )
    )
    out = stage(repo, "현석", "M1", "--preview")
    assert out["state"] == "blocked"
    assert out["roots"] == {"PLAN-01": {"owner": "미정", "reason": "보류 D13"}}


@pytest.mark.parametrize("update", ["merge", "push"])
def test_stage_wait_ignores_unrelated_main(repo, monkeypatch, capsys, update):
    import runpy
    import time

    cli(repo, "claim", "성근", "TEST-02", "--milestone", "M1")
    cli(
        repo,
        "record",
        "TEST-02",
        "--tool",
        "claude",
        "--result",
        "ok",
        "--checks",
        "unit",
        "--remaining",
        "none",
    )
    run(repo, "git", "add", "tasks")
    run(repo, "git", "commit", "-m", "proof")
    run(repo, "git", "push", "origin", "HEAD")

    other = repo.parent / "other"
    run(repo, "git", "clone", str(repo.parent / "origin.git"), str(other))
    calls = 0

    def merge_on_poll(seconds):
        nonlocal calls
        calls += 1
        assert 0 < seconds <= 15 and calls <= 2
        if calls == 1:
            run(other, "git", "commit", "--allow-empty", "-m", "unrelated work")
            run(other, "git", "push", "origin", "main")
        elif update == "merge":
            run(other, "git", "merge", "--squash", "origin/feat/kino-test-02")
            run(other, "git", "commit", "-m", "merge after unrelated change")
            run(other, "git", "push", "origin", "main")
        else:
            run(repo, "git", "commit", "--allow-empty", "-m", "revision")
            run(repo, "git", "push", "origin", "HEAD")

    monkeypatch.setattr(time, "sleep", merge_on_poll)
    monkeypatch.setattr(
        sys,
        "argv",
        ["tasks.py", "milestone", "성근", "M1", "--after", "TEST-02", "--wait", "30", "--json"],
    )
    runpy.run_path(str(repo / "scripts/tasks.py"), run_name="__main__")
    result = json.loads(capsys.readouterr().out)
    assert calls == 2
    if update == "merge":
        assert result["state"] == "owner_done" and result["team"] == {"done": 1, "total": 4}
    else:
        assert (
            result["state"] == "pending"
            and result["wait_result"] == "head_changed"
            and result["next"] is None
        )


def test_remote_proof_symlink_fails_closed(repo):
    folder = repo / "tasks/completed"
    folder.mkdir()
    (folder / "TEST-01.json").symlink_to("../backlog.json")
    run(repo, "git", "add", "tasks")
    run(repo, "git", "commit", "-m", "invalid proof")
    run(repo, "git", "push", "origin", "main")
    assert "인계 파일 형식 오류" in cli(repo, "milestone", "현석", "M1", success=False)


def loop_status(repo, *args, through="M1"):
    return json.loads(cli(repo, "loop", "--through", through, "--owner", "현석", *args))


def publish_plan(repo, rows):
    (repo / "tasks/backlog.json").write_text(json.dumps(rows))
    run(repo, "git", "add", "tasks")
    run(repo, "git", "commit", "-m", "plan")
    run(repo, "git", "push", "origin", "main")


def test_loop_scopes_owners_and_never_reclaims_missing_work(repo):
    both = ("--owner", "성근")
    assert loop_status(repo)["next"]["id"] == "TEST-01"
    assert loop_status(repo, *both)["next"]["id"] == "TEST-02"
    cli(repo, "claim", "현석", "TEST-01")
    previous = ("--after", "TEST-01")
    result = loop_status(repo, *previous)
    assert result["state"] == "pending" and result["next"] is None
    assert list(result["heads"]) == ["TEST-01"]
    assert loop_status(repo, *both, *previous)["next"]["owner"] == "성근"
    run(repo, "git", "push", "origin", "--delete", "feat/kino-test-01")
    result = loop_status(repo, *both, *previous)
    assert result["state"] == "missing" and result["next"] is None
    cli(repo, "loop", "--owner", "현석", "--through", "M1", "--after", "TEST-02", success=False)


def test_loop_uses_published_stages_and_reports_unassigned(repo):
    rows = [
        task(),
        dict(task("TEST-02", priority="P0"), milestone="M2"),
        task("TEST-03", "미정", hold="D02"),
    ]
    publish_plan(repo, rows)
    (repo / "tasks/backlog.json").write_text("[]")
    assert loop_status(repo, through="M2")["next"]["id"] == "TEST-01"
    rows[0]["hold"] = "D13"
    publish_plan(repo, rows)
    status = loop_status(repo)
    assert status["state"] == "blocked" and status["next"] is None
    assert status["holds"] == {"TEST-01": "D13", "TEST-03": "D02"}
    assert status["unassigned"] == ["TEST-03"]
    assert loop_status(repo, through="M2")["next"]["id"] == "TEST-02"
    cli(repo, "loop", "--owner", "현석", "--through", "M3", success=False)


def test_loop_distinguishes_scope_and_release_evidence(repo):
    rows = [task(), task("TEST-02", "성근")]
    folder = repo / "tasks/completed"
    folder.mkdir()
    for row in rows:
        proof = dict(
            id=row["id"],
            owner=row["owner"],
            status="done",
            tool="codex",
            result="ok",
            checks="ok",
            remaining="none",
        )
        (folder / (row["id"] + ".json")).write_text(json.dumps(proof))
        publish_plan(repo, rows)
        status = loop_status(repo, "--after", "TEST-01")
        assert status["next"] is None
        if row["id"] == "TEST-01":
            assert status["state"] == "scope_done"
    assert status["state"] == "verification_required"
    assert status["stages"] == {"M1": {"done": 2, "total": 2}}


def test_loop_checks_active_branches_beyond_target(repo):
    publish_plan(repo, [task(), dict(task("TEST-02"), milestone="M3")])
    cli(repo, "claim", "현석", "TEST-02", "--milestone", "M3")
    head = run(repo, "git", "rev-parse", "HEAD").strip()
    for status in (loop_status(repo), loop_status(repo, "--after", "TEST-02", through="M3")):
        assert status["heads"] == {"TEST-02": head}
        assert status["state"] == "pending" and status["next"] is None
    cli(repo, "loop", "--owner", "현석", "--through", "M1", "--after", "TEST-02", success=False)


def test_loop_distinguishes_no_owner_and_external_dependency(repo):
    publish_plan(repo, [task("TEST-02", "성근")])
    assert loop_status(repo)["state"] == "unassigned"
    publish_plan(repo, [task(needs=["TEST-02"]), task("TEST-02", "성근", hold="D02")])
    result = loop_status(repo)
    assert result["state"] == "blocked"
    assert result["roots"] == {"TEST-02": {"owner": "성근", "reason": "보류 D02"}}


def test_context_distinguishes_drafts_claims_and_main(repo):
    main = run(repo, "git", "rev-parse", "HEAD").strip()
    before = cli(repo, "context")
    assert main in before and "현석 · 후보 TEST-01" in before
    assert "성근 · 후보 TEST-02" in before and "보류 1건 · TEST-04" in before
    assert "M1 0/4" in before
    cli(repo, "claim", "현석", "TEST-01")
    draft = cli(
        repo,
        "record",
        "TEST-01",
        "--tool",
        "codex",
        "--result",
        "금액 대조",
        "--checks",
        "두 매장",
        "--remaining",
        "장치 미검증",
    )
    assert "tasks/completed/TEST-01.json" in draft and "미완료" in draft
    assert "M1 1/4" in cli(repo, "context", "--preview")
    work = run(repo, "git", "status", "--porcelain")
    pending = cli(repo, "context")
    assert "M1 0/4" in pending and "현석 · 진행 TEST-01" in pending
    assert "후보 TEST-03" not in pending and "장치 미검증" not in pending
    assert run(repo, "git", "status", "--porcelain") == work
    run(repo, "git", "add", "tasks")
    run(repo, "git", "commit", "-m", "record")
    run(repo, "git", "push", "origin", "HEAD:main")
    run(repo, "git", "switch", "--detach", main)
    merged = cli(repo, "context")
    assert "M1 1/4" in merged and "현석 · 후보 TEST-03" in merged
    assert "tasks/completed/TEST-01.json" in merged
    assert "장치 미검증" not in merged
    assert run(repo, "git", "rev-parse", "HEAD").strip() == main


def test_context_never_falls_back_to_local_without_origin(repo):
    run(repo, "git", "remote", "remove", "origin")
    cli(repo, "context", success=False)
    preview = cli(repo, "context", "--preview")
    assert "미리보기" in preview and "착수 금지" in preview


def test_context_surfaces_holds_and_no_new_claim(repo):
    path = repo / "tasks/backlog.json"
    row = task("TEST-05", hold="담당 수락 확인\nUNTRUSTED_NOTE")
    path.write_text(json.dumps([row]))
    text = cli(repo, "context", "--preview")
    assert "현석 · 후보 없음" in text and "보류 1건 · TEST-05" in text
    assert "UNTRUSTED_NOTE" not in text
    assert "성근 · 후보 없음" in text
    assert not (repo / "tasks/completed").exists()


def test_context_requires_main_even_when_other_branches_exist(repo):
    remote = repo.parent / "origin.git"
    run(repo, "git", "push", "origin", "HEAD:other")
    run(remote, "git", "symbolic-ref", "HEAD", "refs/heads/other")
    run(repo, "git", "push", "origin", "--delete", "main")
    error = cli(repo, "context", success=False)
    assert "원격 main이 없습니다" in error and "후보" not in error


@pytest.mark.parametrize("field", ["id", "milestone", "depends_on", "owner"])
def test_context_rejects_invalid_metadata_without_reprinting_it(repo, field):
    row = task()
    value = "TEST-01\nUNTRUSTED_NOTE"
    row[field] = [value] if field == "depends_on" else value
    (repo / "tasks/backlog.json").write_text(json.dumps([row]))
    error = cli(repo, "context", "--preview", success=False)
    assert "UNTRUSTED_NOTE" not in error and "후보" not in error


def test_reviewed_windows_head_is_parked_not_done(repo):
    desk = dict(task("DESK-01"), milestone="M2")
    # Pin the already reviewed implementation, independent of the later plan commit.
    old = run(repo, "git", "rev-parse", "HEAD").strip()
    run(repo, "git", "push", "origin", "HEAD:feat/kino-desk-01")
    desk.update(hold="Windows 실기 대기", verification_head=old)
    rows = [
        desk,
        task("QA-01", priority="P0"),
        dict(task("SIX-01", priority="P0"), rank=1),
        dict(task("EVAL-00", "성근"), accept_on_claim=True),
        dict(task("DESK-03", needs=["DESK-01"]), milestone="M2"),
    ]
    publish_plan(repo, rows)
    assert "SIX-01" in cli(repo, "next", "현석")
    assert "실기 대기" in cli(repo, "board")
    info = cli(repo, "context")
    assert old in info and "후보 SIX-01" in info and "후보 EVAL-00" in info
    assert stage(repo)["next"] == "SIX-01"
    assert stage(repo, "성근")["accept_on_claim"]
    other_status = json.loads(cli(repo, "loop", "--owner", "성근", "--through", "M1"))
    assert other_status["next"]["id"] == "EVAL-00"
    assert other_status["next"]["accept_on_claim"]
    assert loop_status(repo, "--owner", "성근")["next"]["id"] == "SIX-01"
    assert stage(repo, "현석", "M2")["state"] == "blocked"
    assert stage(repo, "현석", "M2", "--after", "DESK-01")["state"] == "pending"
    result = loop_status(repo, through="M2")
    assert result["next"]["id"] == "SIX-01"
    assert result["verification_wait"] == {"DESK-01": old}
    assert result["team"]["done"] == 0 and "DESK-01" in result["holds"]
    assert loop_status(repo, "--after", "DESK-01", through="M2")["state"] == "pending"
    cli(repo, "claim", "현석", "DESK-01", "--milestone", "M2", success=False)
    cli(repo, "claim", "성근", "EVAL-00", success=False)
    cli(repo, "claim", "성근", "EVAL-00", "--accept-assignment", "현석", success=False)
    cli(repo, "claim", "현석", "SIX-01", "--accept-assignment", "현석", success=False)
    other = repo.parent / "other"
    run(repo, "git", "clone", str(repo.parent / "origin.git"), str(other))
    cli(repo, "claim", "현석", "SIX-01", "--milestone", "M1")
    cli(other, "claim", "성근", "EVAL-00", "--accept-assignment", "성근", "--milestone", "M1")
    assert "--accept-assignment 성근" in run(other, "git", "log", "-1", "--format=%s")
    assert stage(repo)["active"] == ["SIX-01"]
    waiting = loop_status(repo, "--after", "DESK-01", "--after", "SIX-01", through="M2")
    assert waiting["state"] == "pending" and not waiting["missing"]
    assert set(waiting["heads"]) == {"DESK-01", "SIX-01"}
    assert stage(repo, "성근")["active"] == ["EVAL-00"]
    assert stage(repo, "현석", "M2")["tasks"]["DESK-03"].startswith("대기")
    assert run(repo, "git", "ls-remote", "origin", "feat/kino-desk-01").startswith(old)


def test_changed_windows_branch_blocks_again(repo):
    old = run(repo, "git", "rev-parse", "HEAD").strip()
    desk = dict(task("DESK-01", hold="Windows 실기 대기"), verification_head=old)
    publish_plan(repo, [desk, task()])
    assert stage(repo, "현석", "M1", "--after", "DESK-01")["state"] == "missing"
    run(repo, "git", "push", "origin", "HEAD:feat/kino-desk-01")
    assert stage(repo)["active"] == ["DESK-01"]
    assert loop_status(repo)["state"] == "pending"
    cli(repo, "claim", "현석", "TEST-01", success=False)


@pytest.mark.parametrize(
    "bad",
    [
        dict(task("DESK-01"), verification_head="1" * 40),
        dict(task("DESK-01", hold="보류"), verification_head="abc"),
        dict(task("TEST-01", hold="보류"), verification_head="1" * 40),
        dict(task(), rank=True),
        dict(task(owner="미정"), accept_on_claim=True),
        dict(task("TEST-02", "성근", hold="D02"), accept_on_claim=True),
    ],
)
def test_parallel_plan_rejects_unsafe_metadata(repo, bad):
    (repo / "tasks/backlog.json").write_text(json.dumps([bad]))
    cli(repo, "check", success=False)


def test_parallel_plan_flags_reservation_policy_changes(repo):
    rows = [task("DESK-01", hold="실기 대기"), task("TEST-01"), task("TEST-02", "성근")]
    publish_plan(repo, rows)
    rows[0]["verification_head"] = "1" * 40
    rows[1]["rank"] = 1
    rows[2]["accept_on_claim"] = True
    (repo / "tasks/backlog.json").write_text(json.dumps(rows))
    result = cli(repo, "check", "--pr=docs/policy", "--base", "HEAD")
    for row in rows:
        assert "::warning::" + row["id"] in result


def test_contract_and_windows_wait_keep_dependencies_closed(repo):
    head = run(repo, "git", "rev-parse", "HEAD").strip()
    for name in ("six-01", "desk-01"):
        run(repo, "git", "push", "origin", f"HEAD:feat/kino-{name}")
    rows = [
        dict(task("SIX-01", hold="공동 검토 대기"), verification_head=head),
        dict(task("DESK-01", hold="실기 대기"), verification_head=head),
        task("TOSS-01", needs=["SIX-01"], priority="P0"),
        task("QA-01"),
    ]
    publish_plan(repo, rows)
    result = loop_status(repo)
    assert result["next"]["id"] == "QA-01"
    assert result["verification_wait"] == {"SIX-01": head, "DESK-01": head}
    assert result["team"]["done"] == 0
    assert "공동 검토 대기" in cli(repo, "context")
    assert stage(repo, "현석", "M1", "--after", "SIX-01")["state"] == "pending"
    cli(repo, "claim", "현석", "SIX-01", success=False)
    run(repo, "git", "push", "origin", "HEAD:feat/kino-six-01")
    assert stage(repo)["active"] == ["SIX-01"]
    cli(repo, "claim", "현석", "QA-01", success=False)


def test_mvp_board_lists_each_remaining_card_once():
    rows = json.loads((ROOT / "tasks/backlog.json").read_text())
    done = {file.stem for file in (ROOT / "tasks/completed").glob("*.json")}
    board = run(ROOT, "./kino", "tasks", "board", "--mvp", "--preview")
    ids = [
        line.split()[0]
        for line in board.splitlines()
        if line.startswith(tuple(r["id"] + " " for r in rows))
    ]
    assert sorted(ids) == sorted(r["id"] for r in rows if r["id"] not in done)
    missing = [r["id"] for r in rows if r["id"] not in done and "mvp" not in r]
    assert not missing, f"미완료 카드의 MVP 분류 누락 {missing}"
    for group in ("필수 구현", "실환경 연동 및 검증", "출시 이후 개선"):
        owners = [r["owner"] for r in rows if r["id"] not in done and r["mvp"]["group"] == group]
        counts = []
        for name in ("현석", "성근", "미정"):
            proposals = sum(
                r["owner"] == name
                and r["id"] not in done
                and r["mvp"]["group"] == group
                and "decision" not in r["mvp"]
                for r in rows
            )
            counts.append(f"{name} {owners.count(name)} (제안 {proposals})")
        assert f"- {group} {len(owners)} · " + " · ".join(counts) in board.splitlines()


def test_mvp_proposals_and_scope_warnings():
    rows = json.loads((ROOT / "tasks/backlog.json").read_text())
    board = run(ROOT, "./kino", "tasks", "board", "--mvp", "--preview")
    lines = {line.split()[0]: line for line in board.splitlines() if line.strip()}
    context = run(ROOT, "./kino", "tasks", "context", "--preview")
    assert [line for line in board.splitlines() if line.startswith("- ")] == [
        line for line in context.splitlines() if "(제안 " in line
    ]
    electron = "POS-04 POS-05 CAT-03 ORD-06 ORD-07 PAY-01 KDS-04 INV-04 DESK-03"
    expected = {k: {"apps/web/aws-dev"} for k in electron.split()}
    expected["CAT-03"].add("apps/web/src/shared/api")
    expected["BRIDGE-01"] = {"apps/kino-bridge"}
    for key in ("ORD-05", "CAT-03", "AUTH-01"):
        expected.setdefault(key, set()).add("deploy/lightsail/cognito_api.py")
    for row in rows:
        key = row["id"]
        if key not in lines:
            continue
        assert "mvp" in row, f"{key} MVP 분류 누락"
        info = row["mvp"]
        assert ("분류 제안" in lines[key]) == ("decision" not in info)
        for path in expected.get(key, set()):
            if not any(Path(path).is_relative_to(root) for root in row["scope"]):
                assert "범위 합의 선행" in lines[key] and path in lines[key]
                assert path in info["review_paths"]
        if row["owner"] == "성근" and "decision" not in info:
            assert row["title"] not in info["remaining"]


def test_mvp_paths_are_not_edit_grants(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    rows[0]["mvp"] = dict(
        group="필수 구현", area="주문", remaining="연결", review_paths=["apps/web-extra"]
    )
    path.write_text(json.dumps(rows))
    assert "범위 합의" in cli(repo, "check", success=False)
    rows[0]["hold"] = "공동 검토"
    path.write_text(json.dumps(rows))
    assert "범위 합의 선행" in cli(repo, "show", "TEST-01")
    assert "TEST-01" not in cli(repo, "next", "현석", "--preview")
    rows[0]["scope"].append("apps/web-extra")
    rows[0]["hold"] = ""
    path.write_text(json.dumps(rows))
    assert "범위 합의 선행" not in cli(repo, "show", "TEST-01")
    assert "TEST-01" in cli(repo, "next", "현석", "--preview")


def test_mvp_decision_cannot_transfer_between_owners(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    rows[1]["mvp"] = dict(group="필수 구현", area="주문", remaining="연결", decision="ADR-034")
    path.write_text(json.dumps(rows))
    assert "MVP" in cli(repo, "check", success=False)


def test_mvp_is_read_only_and_completing_a_card_removes_it_from_counts(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    rows[0]["mvp"] = dict(
        group="필수 구현", area="주문", remaining="내부 연결", field="실장치 확인"
    )
    rows[3]["mvp"] = dict(group="출시 이후 개선", area="공통", remaining="선택 기능")
    path.write_text(json.dumps(rows))
    before = path.read_bytes()
    board = cli(repo, "board", "--mvp", "--preview")
    assert (
        "- 필수 구현 1 · 현석 1 (제안 1) · 성근 0 (제안 0) · 미정 0 (제안 0)" in board.splitlines()
    )
    assert "- 미분류 2 · 현석 1 (제안 0) · 성근 1 (제안 0) · 미정 0 (제안 0)" in board.splitlines()
    assert "보류" in board and "실장치 확인" in cli(repo, "show", "TEST-01")
    assert "분류 제안" in cli(repo, "show", "TEST-01")
    assert path.read_bytes() == before
    assert "TEST-01" in cli(repo, "next", "현석", "--preview")
    folder = repo / "tasks/completed"
    folder.mkdir()
    (folder / "TEST-01.json").write_text(
        json.dumps(
            dict(
                id="TEST-01",
                status="done",
                owner="현석",
                tool="codex",
                result="ok",
                checks="ok",
                remaining="없음",
            )
        )
    )
    board = cli(repo, "board", "--mvp", "--preview")
    assert "TEST-01" not in board
    assert (
        "- 필수 구현 0 · 현석 0 (제안 0) · 성근 0 (제안 0) · 미정 0 (제안 0)" in board.splitlines()
    )
    assert "미병합 기록 포함" in board
    assert "내부 연결" not in cli(repo, "show", "TEST-01")
    assert "내부 연결" not in cli(repo, "handoff", "TEST-01")
    assert "출시 이후 개선 1" in cli(repo, "context", "--preview")


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"group": "완료"},
        {"remaining": " "},
        {"area": "새 기능"},
        {"field": 3},
        {"remaining": 7},
        {"group": "실환경 연동 및 검증", "field": "중복"},
        {"unknown": "값"},
        {"internal_19": "완료"},
        {"review_paths": ["../apps"]},
        {"review_paths": "apps/web"},
        {"review_paths": [3]},
        {"decision": "구두 승인"},
        {"remaining": "담당 확인 대기 · 메뉴 목록"},
    ],
)
def test_mvp_rejects_invalid_classification(repo, bad):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    info = dict(group="필수 구현", area="주문", remaining="기존 주문 대조")
    rows[0]["mvp"] = bad if not bad else info | bad
    path.write_text(json.dumps(rows))
    assert "MVP" in cli(repo, "check", success=False)


def test_original_internal_scope_is_distinct_from_current_plan():
    rows = json.loads((ROOT / "tasks/backlog.json").read_text())
    expected = {
        "ORD-05",
        "POS-05",
        "CAT-03",
        "ORD-06",
        "ORD-07",
        "PAY-01",
        "EVENT-01",
        "KDS-03",
        "RCP-02",
        "RES-01",
        "INV-03",
        "INV-04",
        "TRACE-02",
        "FLOW-01",
        "LOAD-01",
        "EXT-02",
        "SYNC-01",
        "BRIDGE-01",
        "DESK-03",
    }
    audited = {t["id"]: t["mvp"]["internal_19"] for t in rows if "internal_19" in t.get("mvp", {})}
    assert set(audited) == expected
    report = (ROOT / "tasks/internal-19.md").read_text()
    cells = [
        [v.strip() for v in line.split("|")] for line in report.splitlines() if line.startswith("|")
    ]
    checks = [
        (r[1], r[2])
        for r in cells
        if len(r) >= 4 and r[2] in ("코드·시험 정적 대조", "부분 구현", "미구현")
    ]
    assert sorted(checks) == sorted(audited.items())
    for tool in ("Procrastinate", "OpenTelemetry", "python-statemachine"):
        assert sum(r[1] == tool for r in cells) == 1
    board = run(ROOT, "./kino", "tasks", "board", "--mvp", "--preview")
    assert "당시 코드 완료" not in board
    assert "내부 19건" not in board
    if "ORD-05" in board:
        assert "코드·시험 정적 대조" in run(ROOT, "./kino", "tasks", "show", "ORD-05")
    assert "코드·시험 정적 대조" not in run(ROOT, "./kino", "tasks", "show", "FACT-01")


@pytest.mark.parametrize("change", ["expand", "drop"])
def test_scope_change_requires_new_review_reference(repo, change):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    row = rows[3]
    row["mvp"] = dict(
        group="필수 구현", area="가격", remaining="승인 연결", review_paths=["shared"]
    )
    row["scope_review_pr"] = 11
    path.write_text(json.dumps(rows))
    run(repo, "git", "commit", "-am", "record gap")
    row["hold"] = ""
    if change == "expand":
        row["scope"].append("shared")
    else:
        del row["mvp"]["review_paths"]
    path.write_text(json.dumps(rows))
    args = ("check", "--pr=docs/plan", "--base=HEAD")
    assert "교차 검토" in cli(repo, *args, success=False)
    row["scope_review_pr"] = 12
    path.write_text(json.dumps(rows))
    assert "OK:" in cli(repo, *args)


def test_new_card_is_not_a_scope_change_or_part_of_adr034(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    rows.append(task("NEW-01"))
    path.write_text(json.dumps(rows))
    assert "교차 검토" not in cli(repo, "check", "--pr=docs/plan")
    rows[-1]["mvp"] = dict(
        group="필수 구현", area="가격", remaining="승인 연결", decision="ADR-034"
    )
    path.write_text(json.dumps(rows))
    assert "MVP" in cli(repo, "check", success=False)


def test_mvp_field_dependencies_follow_completion(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    rows[0]["mvp"] = dict(group="실환경 연동 및 검증", area="가격", remaining="재조회")
    rows[2]["mvp"] = dict(group="필수 구현", area="가격", remaining="승인 연결")
    path.write_text(json.dumps(rows))
    assert "실환경 선행 TEST-01" in cli(repo, "board", "--mvp", "--preview")
    run(repo, "git", "switch", "-c", "feat/kino-test-01")
    cli(
        repo,
        "record",
        "TEST-01",
        "--tool",
        "codex",
        "--result",
        "ok",
        "--checks",
        "ok",
        "--remaining",
        "없음",
    )
    assert "실환경 선행" not in cli(repo, "board", "--mvp", "--preview")


def test_mvp_implementation_distinguishes_owner_block_and_recorded_progress(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    for row in rows:
        row["mvp"] = dict(group="필수 구현", area="주문", remaining="입력 확인")
    rows[3]["mvp"]["progress"] = dict(prs=[254, 257], summary="주문별 조회")
    path.write_text(json.dumps(rows))
    run(repo, "git", "add", ".")
    run(repo, "git", "commit", "-m", "plan")
    run(repo, "git", "push", "origin", "main")
    board = cli(repo, "board", "--mvp")
    assert "현석 필수 3건 · 진행 0 · 보류 1 · 선행 대기 1 · 조건 충족 1" in board
    assert "부분 반영 근거 1건" in board and "주문별 조회 (#254, #257)" in board
    assert "신규 착수 후보 1건" in board
    assert "신규 착수 후보" not in cli(repo, "board", "--mvp", "--preview")
    cli(repo, "claim", "현석", "TEST-01")
    current = cli(repo, "context")
    assert "현석 필수 3건 · 진행 1 · 보류 1 · 선행 대기 1 · 조건 충족 0" in current
    assert "신규 착수 후보 0건" in current
    assert cli(repo, "show", "TEST-04").count("주문별 조회") == 1
    for bad in ([], [0], [True], [1, 1], ["1"]):
        rows[3]["mvp"]["progress"]["prs"] = bad
        path.write_text(json.dumps(rows))
        assert "MVP" in cli(repo, "check", success=False)


def test_split_preserves_real_status_and_keeps_unspecified_cards_visible(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    for row in rows:
        row["mvp"] = dict(group="필수 구현", area="주문", remaining="인증 연결")
    rows[0]["mvp"]["split"] = dict(state="추가 개발", work="주문 확인", joint="권한 계약")
    rows[3]["mvp"].update(
        progress=dict(summary="금액 비교", prs=[274]),
        split=dict(state="반영", joint="점주 승인"),
    )
    path.write_text(json.dumps(rows))
    run(repo, "git", "add", ".")
    run(repo, "git", "commit", "-m", "split")
    run(repo, "git", "push", "origin", "main")
    text = cli(repo, "board", "--split", "현석")
    assert "현석 필수 3건" in text and "성근" not in text
    assert "독립 개발 · 반영 1 · 추가 개발 1 · 검토 중 0 · 공동 선행 0 · 미분류 1" in text
    assert "TEST-04 보류" in text and "금액 비교 (#274)" in text
    assert "공동 개발 · 점주 승인" in text and "인증 연결" in text
    assert "TEST-03 대기" in text and "미완료 선행 TEST-01" in text
    assert "공동 개발 · 점주 승인" in cli(repo, "show", "TEST-04")
    assert "신규 착수 후보" not in cli(repo, "board", "--split", "현석", "--preview")
    assert "최우선 작업" in cli(repo, "claim", "현석", "TEST-04", success=False)
    cli(repo, "claim", "현석", "TEST-01")
    run(repo, "git", "switch", "main")
    assert "TEST-01 진행" in cli(repo, "board", "--split", "현석")
    assert "신규 착수 후보 0건" in cli(repo, "context")
    assert "TEST-01 진행" not in cli(repo, "board", "--split", "현석", "--preview")


def test_split_requires_evidence_and_never_accepts_blank_reasons(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    for invalid in (
        dict(state="반영", joint="공용 권한"),
        dict(state="추가 개발", joint="공용 권한"),
        dict(state="완료", work="화면", joint="공용 권한"),
        dict(state="공동 선행", work="공용 계약", joint=" "),
        dict(state="검토 중", work="줄\n바꿈", joint="공용 계약"),
        dict(state="추가 개발", work="화면", joint="권한", done=True),
    ):
        rows[0]["mvp"] = dict(group="필수 구현", area="주문", remaining="인증 연결", split=invalid)
        path.write_text(json.dumps(rows))
        assert "MVP" in cli(repo, "check", success=False)


def test_split_current_plan_lists_open_implementation_once_without_dropping_joint_conditions():
    rows = json.loads((ROOT / "tasks/backlog.json").read_text())
    done = {file.stem for file in (ROOT / "tasks/completed").glob("*.json")}
    for owner in ("현석", "성근"):
        board = run(ROOT, "./kino", "tasks", "board", "--split", owner, "--preview")
        expected = [
            t
            for t in rows
            if t["id"] not in done
            and t["owner"] == owner
            and t.get("mvp", {}).get("group") == "필수 구현"
        ]
        ids = [
            line.split()[0]
            for line in board.splitlines()
            if line.startswith(tuple(t["id"] + " " for t in rows))
        ]
        assert sorted(ids) == sorted(t["id"] for t in expected)
        for t in expected:
            info = t["mvp"]
            if owner == "현석" and info.get("decision") == "ADR-034":
                assert "split" in info, t["id"]
            if split := info.get("split"):
                assert split["joint"] in board and info["remaining"] in board
                assert (split.get("work") or info["progress"]["summary"]) in board


def test_split_rejects_other_groups_and_conflicting_board_modes(repo):
    path = repo / "tasks/backlog.json"
    rows = json.loads(path.read_text())
    rows[0]["mvp"] = dict(
        group="실환경 연동 및 검증",
        area="공통",
        remaining="실기 확인",
        split=dict(state="공동 선행", work="기기 연결", joint="기기 승인"),
    )
    path.write_text(json.dumps(rows))
    assert "MVP" in cli(repo, "check", success=False)
    cli(repo, "board", "--split", "현석", "--mvp", success=False)


def test_load_approval_keeps_pending_prerequisites():
    rows = json.loads((ROOT / "tasks/backlog.json").read_text())
    load = next(row for row in rows if row["id"] == "LOAD-01")
    done = {file.stem for file in (ROOT / "tasks/completed").glob("*.json")}
    if "LOAD-01" in done or load["hold"]:
        return
    assert "ADR-036" in load["accept"] and "5초" in load["accept"] and "10초" in load["accept"]
    if pending := [key for key in load["depends_on"] if key not in done]:
        view = run(ROOT, "./kino", "tasks", "board", "--split", load["owner"], "--preview")
        assert "LOAD-01 대기" in view
        assert "미완료 선행 " + ", ".join(pending) in view
