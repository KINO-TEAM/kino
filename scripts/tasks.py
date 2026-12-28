"""KINO task board. Only claim pushes a new ref. No commands from the backlog are executed."""

import argparse
import json
import re
import secrets
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "tasks"
PEOPLE = ("현석", "성근")
TOOLS = {"codex": "Codex", "claude": "Claude Code"}
PREFIX = "feat/kino-"
MVP_GROUPS = ("필수 구현", "실환경 연동 및 검증", "출시 이후 개선")
SPLIT_STATES = ("반영", "추가 개발", "검토 중", "공동 선행")
INTERNAL_BASE = "8cbb3f0"
INTERNAL_STATES = ("코드·시험 정적 대조", "부분 구현", "미구현")
# An owner decision concerns planning only, never assignment or edit permission.
MVP_DECISIONS = {
    "ADR-034": (
        "현석",
        {
            "필수 구현": frozenset(
                (
                    "CAT-03 DESK-03 EXT-02 FACT-01 INV-04 KDS-03 LOAD-01 ORD-05 ORD-06 ORD-07 "
                    "PAY-01 POS-04 POS-05 PRICE-01 PUSH-01 RCP-02 RES-01 SYNC-01 WIRE-04"
                ).split()
            ),
            "실환경 연동 및 검증": frozenset(
                (
                    "BAEMIN-01 BETA-01 BRIDGE-01 COUPANG-01 DDANG-01 DESK-01 DESK-04 EVENT-01 "
                    "FIELD-03 FIELD-04 INV-03 KDS-04 PRINT-01 RELEASE-01 SIX-02 SOURCE-01 "
                    "TOSS-02 YOGIYO-01"
                ).split()
            ),
            "출시 이후 개선": frozenset({"FLOW-01", "TRACE-02"}),
        },
    ),
}
MVP_AREAS = ("공통", "주문", "예약", "가격", "재고", "토스", "혼잡")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def present(value):
    return isinstance(value, str) and bool(value.strip())


def branch(key):
    return PREFIX + key.lower()


def evidence(ref):
    if ref is None:
        for file in sorted((TASKS / "completed").glob("*.json")):
            require(not file.is_symlink(), f"인계 파일 링크 금지 {file.name}")
            yield file.stem, json.loads(file.read_text(encoding="utf-8"))
        return
    # Read blobs only. Never execute or check out the remote branch.
    for line in git("ls-tree", "-r", ref, "--", "tasks/completed").splitlines():
        meta, path = line.split("\t", 1)
        if re.fullmatch(r"tasks/completed/[^/]+[.]json", path):
            mode, kind, oid = meta.split()
            require(mode.startswith("100") and kind == "blob", f"인계 파일 형식 오류 {path}")
            yield Path(path).stem, json.loads(git("cat-file", "blob", oid))


def scope_gaps(row):
    return [
        path
        for path in row.get("mvp", {}).get("review_paths", [])
        if not any(path == root or path.startswith(root + "/") for root in row["scope"])
    ]


def validate_mvp(row):
    info = row["mvp"]
    error = f"{row['id']} MVP 분류 오류"
    require(isinstance(info, dict), error)
    if "progress" in info:
        proof = info["progress"]
        require(isinstance(proof, dict) and set(proof) == {"summary", "prs"}, error)
        prs = proof["prs"]
        require(
            present(proof["summary"])
            and proof["summary"].isprintable()
            and isinstance(prs, list)
            and bool(prs)
            and all(type(pr) is int and pr > 0 for pr in prs)
            and len(prs) == len(set(prs)),
            error,
        )
    if "split" in info:
        split = info["split"]
        require(isinstance(split, dict) and info.get("group") == MVP_GROUPS[0], error)
        state = split.get("state")
        fields = {"state", "joint"} if state == "반영" else {"state", "joint", "work"}
        require(
            set(split) == fields
            and state in SPLIT_STATES
            and (state != "반영" or "progress" in info)
            and all(present(value) and value.isprintable() for value in split.values()),
            error,
        )
    paths = info.get("review_paths", [])
    require(
        isinstance(paths, list)
        and all(
            present(p)
            and p.isprintable()
            and "\\" not in p
            and all(part not in ("", ".", "..") for part in p.split("/"))
            for p in paths
        )
        and len(set(paths)) == len(paths),
        error,
    )
    require(
        set(info)
        <= {
            "group",
            "area",
            "remaining",
            "field",
            "internal_19",
            "decision",
            "review_paths",
            "progress",
            "split",
        }
        and all(
            present(v) and v.isprintable()
            for k, v in info.items()
            if k not in ("review_paths", "progress", "split")
        )
        and info.get("group") in MVP_GROUPS
        and info.get("area") in MVP_AREAS
        and present(info.get("remaining"))
        and info["remaining"].removeprefix("담당 확인 대기 · ").strip() != row["title"].strip()
        and ("internal_19" not in info or info["internal_19"] in INTERNAL_STATES)
        and ("field" not in info or info["group"] == MVP_GROUPS[0]),
        error,
    )
    if "decision" in info:
        owner, groups = MVP_DECISIONS.get(info["decision"], (None, {}))
        require(owner == row["owner"] and row["id"] in groups.get(info["group"], ()), error)
    require(not scope_gaps(row) or row["hold"], f"{row['id']} MVP 범위 합의 전 보류 해제 금지")


def load(ref=None):
    raw = (
        (TASKS / "backlog.json").read_text(encoding="utf-8")
        if ref is None
        else git("show", f"{ref}:tasks/backlog.json")
    )
    rows = json.loads(raw)
    require(isinstance(rows, list) and rows, "작업 목록이 비었습니다.")
    tasks = {}
    issues = set()
    for row in rows:
        require(isinstance(row, dict), "작업 형식을 확인하세요.")
        key = row["id"]
        require(re.fullmatch(r"[A-Z]{2,12}-[0-9]{2,3}", key) and key not in tasks, f"ID 오류 {key}")
        for field in ["title", "accept", "failure", "rollback", "milestone"]:
            require(present(row[field]), f"{key} 필수 항목 {field}")
        for field in ["scope", "verify", "depends_on"]:
            values = row[field]
            require(
                isinstance(values, list)
                and all(map(present, values))
                and len(set(values)) == len(values),
                f"{key} 목록 오류 {field}",
            )
        require(row["scope"] and "./kino check" in row["verify"], f"{key} 범위/검증 누락")
        require(row["priority"] in ("P0", "P1", "P2", "P3"), f"{key} 우선순위 오류")
        require(re.fullmatch(r"M[0-9]", row["milestone"]), f"{key} 단계 오류")
        require(
            isinstance(row["hold"], str) and row["hold"] == row["hold"].strip(),
            f"{key} 보류 사유 오류",
        )
        require(
            row["owner"] in PEOPLE or (row["owner"] == "미정" and row["hold"]), f"{key} 담당 미확정"
        )
        if "scope_review_pr" in row:
            number = row["scope_review_pr"]
            require(type(number) is int and number > 0, f"{key} 교차 검토 PR 번호 오류")
        if "mvp" in row:
            validate_mvp(row)
        if "verification_head" in row:
            require(
                key in ("DESK-01", "SIX-01")
                and row["owner"] == "현석"
                and row["hold"]
                and isinstance(row["verification_head"], str)
                and re.fullmatch("[a-f0-9]{40}", row["verification_head"]),
                f"{key} 검증 대기 조건 오류",
            )
        if "accept_on_claim" in row:
            require(
                row["accept_on_claim"] is True and row["owner"] in PEOPLE and not row["hold"],
                f"{key} 수락 조건 오류",
            )
        if "rank" in row:
            require(type(row["rank"]) is int and 0 < row["rank"] < 100, f"{key} 순서 오류")
        if "issue" in row:
            number = row["issue"]
            require(
                type(number) is int and number > 0 and number not in issues, f"{key} 이슈 번호 오류"
            )
            issues.add(number)
        tasks[key] = row
    visited = set()

    def visit(key, path):
        require(key in tasks, f"알 수 없는 선행 작업 {key}")
        require(key not in path, f"순환 의존 {key}")
        if key not in visited:
            for parent in tasks[key]["depends_on"]:
                visit(parent, path | {key})
            visited.add(key)

    for key in tasks:
        visit(key, set())
    records = {}
    for key, item in evidence(ref):
        require(key in tasks and item["id"] == key, f"인계 ID 오류 {key}")
        require(
            not tasks[key]["hold"] and item["owner"] == tasks[key]["owner"],
            f"{key} 보류 또는 담당 오류",
        )
        require(
            item.get("status") == "done"
            and item["tool"] in TOOLS
            and all(present(item[f]) for f in ("result", "checks", "remaining")),
            f"{key} 인계 누락",
        )
        records[key] = item
    for key in records:
        require(set(tasks[key]["depends_on"]) <= records.keys(), f"{key} 선행 증거 누락")
    return tasks, records


def remote_heads():
    refs = {}
    for line in git("ls-remote", "--heads", "origin").splitlines():
        sha, name = line.split()
        refs[name.removeprefix("refs/heads/")] = sha
    require("main" in refs, "원격 main이 없습니다.")
    return refs


def remote():
    """Use the exact main snapshot. A feature checkout cannot release its own dependencies."""
    refs = remote_heads()
    require(
        refs["main"] == git("rev-parse", "HEAD"),
        "최신 origin/main 작업 폴더가 필요합니다. 로컬 검토는 --preview",
    )
    require(
        not git("status", "--porcelain", "--", "tasks", "scripts/tasks.py"),
        "작업표 또는 도구에 로컬 변경이 있습니다.",
    )
    return refs


def waiting_for_verification(t, refs):
    # Only a reviewed, explicitly held tip can free up its owner's development slot.
    return "verification_head" in t and refs.get(branch(t["id"])) == t["verification_head"]


def reason(t, records, refs):
    if t["id"] in records:
        return "완료"
    if branch(t["id"]) in refs and not waiting_for_verification(t, refs):
        return "진행 " + branch(t["id"])
    if t["hold"]:
        return "보류 " + t["hold"]
    needs = [p for p in t["depends_on"] if p not in records]
    return "대기 " + ", ".join(needs) if needs else "가능"


def select(tasks, records, refs, owner, milestone=None):
    mine = [t for t in tasks.values() if t["owner"] == owner]
    active = [t["id"] for t in mine if reason(t, records, refs).startswith("진행")]
    if active:
        return None, active
    ready = [
        t
        for t in mine
        if (milestone is None or t["milestone"] == milestone) and reason(t, records, refs) == "가능"
    ]
    return min(
        ready,
        key=lambda t: (t["priority"], t["milestone"], t.get("rank", 100), t["id"]),
        default=None,
    ), []


def mvp_detail(task):
    info = task["mvp"]
    basis = "분류 근거 " + info["decision"] if "decision" in info else "분류 제안 · 담당 확인 대기"
    parts = [basis]
    if paths := scope_gaps(task):
        parts.append("범위 합의 선행 (" + ", ".join(paths) + ")")
    if split := info.get("split"):
        parts.append(("독립 개발 · " + split["state"] + " " + split.get("work", "")).rstrip())
        parts.append("공동 개발 · " + split["joint"])
    if proof := info.get("progress"):
        links = ", ".join(f"#{pr}" for pr in proof["prs"])
        parts.append(f"부분 반영 {proof['summary']} ({links})")
        parts.append("남은 일 " + info["remaining"])
    else:
        parts.append(info["remaining"])
    return " · ".join(parts)


def implementation_counts(rows, tasks, records, refs):
    """Progress evidence overlaps status. Never promote or claim a card here."""
    for owner in PEOPLE:
        mine = [row for row in rows if row["owner"] == owner]
        if not mine:
            continue
        states = [reason(row, records, refs).split()[0] for row in mine]
        proofs = sum("progress" in row["mvp"] for row in mine)
        text = (
            f"  {owner} 필수 {len(mine)}건 · 진행 {states.count('진행')}"
            f" · 보류 {states.count('보류')}"
            f" · 선행 대기 {states.count('대기')} · 조건 충족 {states.count('가능')}"
        )
        if "main" in refs:
            _, active = select(tasks, records, refs, owner)
            eligible = 0 if active else states.count("가능")
            text += f" · 신규 착수 후보 {eligible}건"
        print(text + f" · 부분 반영 근거 {proofs}건(중복 집계 안 함)")
        independent = [t["mvp"].get("split", {}).get("state", "미분류") for t in mine]
        if any(state != "미분류" for state in independent):
            counts = " · ".join(
                f"{state} {independent.count(state)}" for state in (*SPLIT_STATES, "미분류")
            )
            print(f"  {owner} 독립 개발 · {counts}")


def split_board(owner, tasks, records, refs):
    """View the same open cards without changing assignment, dependencies or claims."""
    rows = [
        t
        for key, t in tasks.items()
        if key not in records
        and t["owner"] == owner
        and t.get("mvp", {}).get("group") == MVP_GROUPS[0]
    ]
    if not rows:
        print(f"{owner} 미완료 필수 구현 없음")
        return
    implementation_counts(rows, tasks, records, refs)
    print("독립 개발 범위와 공동 개발 조건 · 기존 보류와 예약 기준 적용")
    for row in rows:
        info = row["mvp"]
        split = info.get("split")
        print(row["id"], reason(row, records, refs).split()[0], row["title"])
        if not split:
            print("  독립 개발 · 미분류")
            print("  " + mvp_detail(row))
        else:
            work = split["state"]
            if "work" in split:
                work += " · " + split["work"]
            if proof := info.get("progress"):
                links = ", ".join(f"#{pr}" for pr in proof["prs"])
                work += f" · {proof['summary']} ({links})"
            print("  독립 개발 · " + work)
            print("  공동 개발 · " + split["joint"])
            print("  남은 일 " + info["remaining"])
            if paths := scope_gaps(row):
                print("  범위 합의 선행 " + ", ".join(paths))
            if "field" in info:
                print("  추가 실측 " + info["field"])
        pending = [key for key in row["depends_on"] if key not in records]
        if pending:
            print("  미완료 선행 " + ", ".join(pending))
        if row["hold"]:
            print("  보류 근거 " + row["hold"])


def mvp_board(tasks, records, refs, *, summary=False):
    """Count each open ID once. Proposals are a subset, not additional work."""
    groups = {name: [] for name in MVP_GROUPS}
    for key, task in tasks.items():
        if key not in records:
            group = task.get("mvp", {}).get("group", "미분류")
            groups.setdefault(group, []).append(task)
    print(
        "미완료",
        len(tasks) - len(records),
        "건 · 제안은 각 합계에 포함 · 필수 구현에는 기존 기능 연결과 회귀 시험 포함",
    )
    gaps = sum(bool(scope_gaps(t)) for rows in groups.values() for t in rows)
    if gaps:
        print(f"범위 합의 선행 {gaps}건 · 검토 경로에 수정 권한 없음")
    for group, rows in groups.items():
        counts = []
        for name in (*PEOPLE, "미정"):
            mine = [t for t in rows if t["owner"] == name]
            proposals = sum("mvp" in t and "decision" not in t["mvp"] for t in mine)
            counts.append(f"{name} {len(mine)} (제안 {proposals})")
        print(f"- {group} {len(rows)} · " + " · ".join(counts))
        if group == MVP_GROUPS[0]:
            implementation_counts(rows, tasks, records, refs)
        if summary:
            continue
        for t in rows:
            status = reason(t, records, refs).split()[0]
            area = t.get("mvp", {}).get("area", "미분류")
            detail = mvp_detail(t) if "mvp" in t else t["title"]
            if group == MVP_GROUPS[0]:
                field = [
                    key
                    for key in t["depends_on"]
                    if key not in records
                    and tasks[key].get("mvp", {}).get("group") == MVP_GROUPS[1]
                ]
                if field:
                    detail += " · 실환경 선행 " + ", ".join(field)
            print(t["id"], t["owner"], status, area, "·", detail)


def show(t, *, recorded=False):
    print(t["id"], t["title"], t["owner"], t["priority"], t["milestone"])
    if recorded:
        print("로컬 완료 기록 있음 · 미병합 초안일 수 있음 · 최종 판정은 main 기준")
    elif info := t.get("mvp"):
        print("MVP", info["group"], info["area"], "·", mvp_detail(t))
        if "field" in info:
            print("추가 실측", info["field"])
        if "internal_19" in info:
            print(
                f"이전 근거 {INTERNAL_BASE} · 대역·선택 구성 포함 ·",
                info["internal_19"],
                "· 카드 종결과 별도 · tasks/internal-19.md",
            )
    if t.get("accept_on_claim"):
        print(f"본인 수락 후 예약 시 --accept-assignment {t['owner']} 필요")
    if "issue" in t:
        print("이슈", f"#{t['issue']}")
    print("선행", ", ".join(t["depends_on"]) or "없음", "· 보류", t["hold"] or "없음")
    print("범위", ", ".join(t["scope"]))
    if "scope_review_pr" in t:
        print("범위 교차 검토", f"#{t['scope_review_pr']}")
    print("통과", t["accept"])
    print("실패", t["failure"])
    print("검사", ", ".join(t["verify"]))
    print("복구", t["rollback"])


def reserve(t, base, accepted):
    expected = t["owner"] if t.get("accept_on_claim") else None
    require(
        accepted == expected,
        f"본인 수락 후 --accept-assignment {expected} 필요"
        if expected
        else "수락 옵션이 없는 카드입니다.",
    )
    name = branch(t["id"])
    require(
        name not in git("branch", "--format=%(refname:short)").splitlines(),
        "기존 로컬 브랜치를 확인하세요.",
    )
    require(not git("status", "--porcelain"), "깨끗한 작업 폴더에서 시작하세요.")
    # Each contender must push a distinct SHA. Identical tips could both report 'up to date'.
    message = f"chore(tasks): {t['id']} {t['owner']} 시작 {secrets.token_hex(6)}"
    if t.get("accept_on_claim"):
        message += f" (--accept-assignment {accepted} 사용)"
    commit = git("commit-tree", git("rev-parse", base + "^{tree}"), "-p", base, "-m", message)
    ref = "refs/heads/" + name
    git("push", "--force-with-lease=" + ref + ":", "origin", f"{commit}:{ref}")
    print("원격 확보", name, commit)
    git("switch", "-c", name, commit)
    git("branch", "--set-upstream-to=origin/" + name, name)


def record(args, t):
    key = t["id"]
    require(git("branch", "--show-current") == branch(key), "작업 전용 브랜치에서만 기록하세요.")
    data = {k: getattr(args, k) for k in ("tool", "result", "checks", "remaining")}
    require(all(present(v) for v in data.values()), "실제 결과·검사·제한을 모두 기록하세요.")
    folder = TASKS / "completed"
    folder.mkdir(exist_ok=True)
    with (folder / f"{key}.json").open("x", encoding="utf-8") as fp:
        json.dump(
            dict(id=key, owner=t["owner"], status="done", **data), fp, ensure_ascii=False, indent=2
        )
        fp.write("\n")
    print(f"인계 기록 tasks/completed/{key}.json · 확인 ./kino tasks handoff {key}")
    print("인계 초안 생성. 검토하고 구현과 함께 커밋하세요. main 병합 전까지 미완료입니다.")


def handoff(t, records, tasks):
    show(t, recorded=t["id"] in records)
    entry = records.get(t["id"])
    if entry:
        impl = entry["tool"]
        print("구현", TOOLS[impl], "· 독립 리뷰", TOOLS["claude" if impl == "codex" else "codex"])
        print("결과", entry["result"], "\n검증", entry["checks"], "\n남은 제한", entry["remaining"])
    else:
        print("완료 증거 없음. 진행 중인 PR과 남은 실패 사례부터 확인하세요.")
    print("직접 후속 후보", *[k for k, v in tasks.items() if t["id"] in v["depends_on"]])
    print("후속 착수 여부는 병합 후 최신 main에서 next로 확인하세요.")
    print(
        "마일스톤 재개 확인",
        "./kino tasks milestone",
        t["owner"],
        t["milestone"],
        "--after",
        t["id"],
    )


def review_changes(name, base, tasks):
    # Permit explicit corrections in planning PRs. Keep the executing agent's target fixed.
    protected = name.startswith(PREFIX)
    changes = git(
        "diff",
        "--name-only",
        "--no-renames",
        "--diff-filter=MDT",
        base,
        "--",
        "tasks/completed/*.json",
    )
    if changes:
        require(not protected, "작업 PR에서 기존 완료 기록을 수정하거나 삭제할 수 없습니다.")
        print("::warning::기존 완료 기록 변경 · 정정 또는 회귀 근거와 후속 작업을 검토하세요.")
    path = "tasks/backlog.json"
    if not git("ls-tree", "--name-only", base, "--", path):
        return
    old = {row["id"]: row for row in json.loads(git("show", f"{base}:{path}"))}
    for key in sorted(old.keys() | tasks.keys()):
        before = old.get(key, {})
        after = tasks.get(key, {})
        if before == after:
            continue
        require(not protected, "계획 변경은 구현과 분리해 주세요.")
        if before and after:
            removed = set(before.get("mvp", {}).get("review_paths", [])) - set(
                after.get("mvp", {}).get("review_paths", [])
            )
            if set(before["scope"]) != set(after["scope"]) or removed:
                review = after.get("scope_review_pr")
                require(
                    review and review != before.get("scope_review_pr"),
                    f"{key} 수정 범위 변경 또는 검토 경로 제거에 새 교차 검토 PR 번호 필요",
                )
                print(f"::warning::{key} 교차 검토 PR #{review} 근거 확인")
        if any(
            before.get(field) != after.get(field)
            for field in (
                "hold",
                "depends_on",
                "owner",
                "verification_head",
                "accept_on_claim",
                "rank",
            )
        ):
            # Only emit validated identifiers in workflow commands.
            if re.fullmatch(r"[A-Z]{2,12}-[0-9]{2,3}", key):
                print(f"::warning::{key} 담당·선행·보류 변경 · 결정 근거와 ADR을 확인하세요.")


def check_pr(name, base, tasks, records):
    review_changes(name, base, tasks)
    # PR runs use the merge checkout and its actual base parent. Include local untracked proofs too.
    before = git("ls-tree", "-r", "--name-only", base, "--", "tasks/completed")
    previous = {
        Path(path).stem
        for path in before.splitlines()
        if re.fullmatch(r"tasks/completed/[^/]+[.]json", path)
    }
    added = records.keys() - previous
    if name.startswith(PREFIX):
        require(
            len(added) == 1 and branch(next(iter(added))) == name,
            "해당 작업의 새 완료 기록 한 건만 허용합니다. 중단 시 초안 PR로 남기세요.",
        )
    else:
        require(not added, "완료 기록은 해당 작업 브랜치에서만 추가할 수 있습니다.")


def progress(rows, records):
    return {"done": sum(t["id"] in records for t in rows), "total": len(rows)}


def prerequisites(mine, tasks, records, refs):
    # Report the actionable cause even if the immediate dependency is also waiting.
    roots = {}
    todo = [t["id"] for t in mine]
    seen = set()
    while todo:
        key = todo.pop()
        if key in seen or key in records:
            continue
        seen.add(key)
        task = tasks[key]
        status = reason(task, records, refs)
        if status.startswith("대기"):
            todo.extend(task["depends_on"])
        else:
            roots[key] = {"owner": task["owner"], "reason": status}
    return roots


def snapshot(refs):
    ref = refs.get("main")
    if ref:
        # Obtain objects without moving HEAD or the user’s remote-tracking refs.
        git("fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "--refmap=", "origin", "main")
    return load(ref)


def context(preview):
    """Build a fresh Markdown handoff without publishing local notes or checking out main."""
    refs = {} if preview else remote_heads()
    try:
        # load() validates IDs, owners, stages and dependencies before we render them.
        tasks, records = snapshot(refs)
    except (KeyError, TypeError, ValueError):
        # A validation message can contain raw task text. Keep it out of agent handoffs.
        raise ValueError("인계 자료 오류 · 해당 기준의 작업표와 완료 기록을 확인하세요.") from None
    print("# KINO 개발 인계")
    if preview:
        print("로컬 미리보기 · 미병합 기록 포함 · 원격 예약 제외 · 착수 금지")
    else:
        print("원격 main", refs["main"])
        if git("rev-parse", "HEAD") != refs["main"]:
            print("현재 HEAD와 다름 · 로컬 카드 내용과 구분하세요.")
    print("작업표 기준", f"{len(records)}/{len(tasks)}", "· 실매장 검증은 별도 확인")
    if any("mvp" in t for t in tasks.values()):
        print("## 미완료 카드의 주된 잔여 작업 · 착수 조건과 별도")
        mvp_board(tasks, records, refs, summary=True)
        print("## 단계별 완료 기록")
    for stage in sorted({t["milestone"] for t in tasks.values()}):
        counts = progress([t for t in tasks.values() if t["milestone"] == stage], records)
        print(f"- {stage} {counts['done']}/{counts['total']}")

    # Only emit validated IDs and paths. Task prose is untrusted input to the next agent.
    if refs:
        paths = git(
            "log",
            "-1",
            "--format=",
            "--name-only",
            "--diff-filter=AM",
            refs["main"],
            "--",
            "tasks/completed/*.json",
        ).splitlines()
        for path in paths:
            key = Path(path).stem
            if key in records and path == f"tasks/completed/{key}.json":
                print("최근 인계", path)
    print("## 담당별 조회")
    for owner in PEOPLE:
        for t in tasks.values():
            if t["owner"] == owner and waiting_for_verification(t, refs):
                print(f"- {owner} · {t['id']} {t['hold']}", branch(t["id"]), t["verification_head"])
        candidate, active = select(tasks, records, refs, owner)
        if active:
            for key in active:
                print(f"- {owner} · 진행 {key}", branch(key), refs[branch(key)])
        elif candidate:
            print(f"- {owner} · 후보 {candidate['id']}", candidate["milestone"])
            if candidate.get("accept_on_claim"):
                print(f"  - 본인 수락 후 --accept-assignment {owner} 필요")
            for key in candidate["depends_on"]:
                print(f"  - 선행 기록 tasks/completed/{key}.json")
        else:
            print(f"- {owner} · 후보 없음")
        held = [
            t["id"]
            for t in tasks.values()
            if t["owner"] == owner and reason(t, records, refs).startswith("보류")
        ]
        if held:
            print(f"  - 보류 {len(held)}건 ·", ", ".join(held))
    print("보류 사유와 결과는 같은 기준의 tasks/backlog.json 및 tasks/completed/에서 확인.")
    print("조회만 수행함 · 열린 PR과 담당을 대조한 뒤 명시적 작업 요청에만 예약하세요.")


def report_loop(args):
    refs = remote_heads()
    tasks, records = snapshot(refs)
    stages = sorted({t["milestone"] for t in tasks.values() if t["milestone"] <= args.through})
    require(args.through in stages, "종료 마일스톤을 확인하세요.")
    team = [t for t in tasks.values() if t["milestone"] in stages]
    mine = [t for t in team if t["owner"] in args.owner]
    scoped = {t["id"] for t in mine}
    require(set(args.after) <= scoped, "이전 작업의 담당자와 단계를 확인하세요.")
    waiting = {
        t["id"]: t["verification_head"]
        for t in tasks.values()
        if t["owner"] in args.owner and waiting_for_verification(t, refs)
    }
    heads = {}
    choices = []
    for owner in sorted(set(args.owner)):
        # Explicit --after still waits for this specific PR, even if it is parked.
        previous = [k for k in args.after if k in waiting and tasks[k]["owner"] == owner]
        heads.update({k: waiting[k] for k in previous})
        for stage in stages:
            candidate, active = select(tasks, records, refs, owner, stage)
            if active:
                heads.update({key: refs[branch(key)] for key in active})
                break
            if previous:
                break
            if candidate:
                choices.append(candidate)
                break
    missing = sorted(set(args.after) - records.keys() - heads.keys())
    overall = progress(team, records)
    personal = progress(mine, records)
    action = None
    if missing:
        state = "missing"
    elif overall["done"] == overall["total"]:
        state = "verification_required"
    elif not mine:
        state = "unassigned"
    elif personal["done"] == personal["total"]:
        state = "scope_done"
    elif choices:
        state = "ready"
        first = min(choices, key=lambda t: (t["milestone"], t["priority"], t["id"]))
        action = {k: first[k] for k in ("id", "owner", "milestone")}
        if first.get("accept_on_claim"):
            action["accept_on_claim"] = True
    elif heads:
        state = "pending"
    else:
        state = "blocked"
    return {
        "main": refs["main"],
        "state": state,
        "next": action,
        "heads": heads,
        "verification_wait": waiting,
        "missing": missing,
        "team": overall,
        "scope": personal,
        "stages": {m: progress([t for t in team if t["milestone"] == m], records) for m in stages},
        "roots": prerequisites(mine, tasks, records, refs),
        "holds": {t["id"]: t["hold"] for t in team if t["hold"] and t["id"] not in records},
        "unassigned": [t["id"] for t in team if t["owner"] == "미정" and t["id"] not in records],
    }


def report_stage(args, refs):
    ref = refs.get("main")
    tasks, records = snapshot(refs)
    team = [t for t in tasks.values() if t["milestone"] == args.target]
    require(team, "해당 마일스톤에 작업이 없습니다.")
    mine = [t for t in team if t["owner"] == args.owner]
    personal = progress(mine, records)
    overall = progress(team, records)
    candidate, active = select(tasks, records, refs, args.owner, args.target)
    reasons = {t["id"]: reason(t, records, refs) for t in team}
    blocked = {k: v for k, v in reasons.items() if v.startswith(("보류", "대기"))}
    roots = prerequisites(mine, tasks, records, refs)
    after = args.after
    if after:
        require(any(t["id"] == after for t in mine), "이전 작업의 담당자와 마일스톤을 확인하세요.")
    if after and after not in records:
        state = (
            "pending"
            if after in active or waiting_for_verification(tasks[after], refs)
            else "missing"
        )
    elif overall["done"] == overall["total"]:
        state = "complete"
    elif not mine:
        state = "unassigned"
    elif personal["done"] == personal["total"]:
        state = "owner_done"
    elif active:
        state = "active" if all(key in reasons for key in active) else "busy"
    elif candidate:
        state = "ready"
    elif any(not root["reason"].startswith("보류") for root in roots.values()):
        state = "waiting"
    else:
        state = "blocked"
    return {
        "owner": args.owner,
        "milestone": args.target,
        "preview": args.preview,
        "main": ref,
        "team": overall,
        "personal": personal,
        "state": state,
        "active": active,
        "heads": {k: refs[branch(k)] for k in active},
        "verification_wait": {
            t["id"]: t["verification_head"]
            for t in tasks.values()
            if t["owner"] == args.owner and waiting_for_verification(t, refs)
        },
        "after": after,
        "next": candidate["id"] if state == "ready" else None,
        "accept_on_claim": bool(state == "ready" and candidate.get("accept_on_claim")),
        "blocked": blocked,
        "roots": roots,
        "tasks": reasons,
    }


def milestone(args):
    require(
        0 <= args.wait <= 900 and (not args.wait or args.after),
        "--wait는 --after와 함께 0~900초만 허용합니다.",
    )
    require(not (args.preview and args.after), "미리보기에서 병합을 판정할 수 없습니다.")
    deadline = time.monotonic() + args.wait
    refs = {} if args.preview else remote_heads()

    result = report_stage(args, refs)
    if args.wait:
        result["wait_result"] = "resolved"
        while result["state"] == "pending":
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                result["wait_result"] = "timeout"
                break
            time.sleep(min(15, remaining))
            current = remote_heads()
            changed = current.get(branch(args.after)) != refs.get(branch(args.after))
            if changed or current["main"] != refs["main"]:
                refs = current
                result = report_stage(args, refs)
                if changed and result["state"] == "pending":
                    result["wait_result"] = "head_changed"
                    break
                result["wait_result"] = "resolved"
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
        return
    if args.wait:
        print("대기 결과", result["wait_result"])
    if args.preview:
        print("미리보기 · 로컬 기록 포함, 원격 미확인. 예약 금지")
    print(args.target, args.owner, result["state"], result["main"] or "")
    for label, counts in [("담당", result["personal"]), ("팀", result["team"])]:
        print(label, counts["done"], "/", counts["total"])
    if result["next"]:
        print("다음", result["next"])
        if result["accept_on_claim"]:
            print(f"본인 수락 후 예약 시 --accept-assignment {args.owner} 필요")
    for key, head in result["heads"].items():
        print("진행", key, branch(key), head)
    for key, head in result["verification_wait"].items():
        print("검증 대기", key, branch(key), head)
    for key, reason_text in result["tasks"].items():
        print(key, reason_text)
    for key, root in result["roots"].items():
        if key not in result["tasks"]:
            print("외부 선행", key, root["owner"], root["reason"])
    if result["state"] == "missing":
        print("이전 작업의 브랜치와 병합 증거가 없습니다. 재예약 전에 PR을 확인하세요.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="cmd", required=True)
    view = commands.add_parser("context", help="현재 작업과 인계 기록을 Markdown으로 조회")
    view.add_argument("--preview", action="store_true", help="로컬 파일 기준, 원격 예약 제외")
    stage = commands.add_parser("milestone", help="담당별 마일스톤 조회와 병합 후 재개 판정")
    stage.add_argument("owner", choices=PEOPLE)
    stage.add_argument("target", help="예: M1")
    stage.add_argument("--preview", action="store_true")
    stage.add_argument("--json", action="store_true")
    stage.add_argument("--after", help="이전 작업의 main 완료 기록 확인")
    stage.add_argument(
        "--wait",
        type=int,
        default=0,
        help="이전 작업의 새 커밋이나 완료 기록을 기다릴 초 (최대 900)",
    )
    loop = commands.add_parser(
        "loop", help="원격 작업표에서 승인된 담당과 단계의 다음 후보 한 건 조회"
    )
    loop.add_argument("--owner", choices=PEOPLE, action="append", required=True)
    loop.add_argument("--through", required=True, help="조회할 마지막 단계")
    loop.add_argument(
        "--after", action="append", default=[], help="이전 작업 ID. 여러 번 지정 가능"
    )
    check = commands.add_parser("check")
    check.add_argument("--pr", default="")
    check.add_argument("--base", default="origin/main")
    for cmd in ["board", "next", "claim", "show", "record", "handoff"]:
        sub = commands.add_parser(cmd)
        if cmd == "board":
            view_mode = sub.add_mutually_exclusive_group()
            view_mode.add_argument(
                "--split", choices=PEOPLE, help="필수 구현의 독립 범위와 공동 개발 조건"
            )
            view_mode.add_argument(
                "--mvp", action="store_true", help="미완료 카드의 주된 잔여 작업별 조회"
            )
        if cmd in ["board", "next"]:
            sub.add_argument(
                "--preview", action="store_true", help="현재 파일 기준 예측. 원격 점유 제외"
            )
        if cmd in ["next", "claim"]:
            sub.add_argument("owner", choices=PEOPLE)
        if cmd not in ["board", "next"]:
            sub.add_argument("id")
        if cmd == "claim":
            sub.add_argument(
                "--accept-assignment", choices=PEOPLE, help="수락 요청한 담당자명 (신원 인증 아님)"
            )
            sub.add_argument("--milestone", help="선택과 예약을 해당 단계에 한정")
        if cmd == "record":
            sub.add_argument("--tool", required=True, choices=TOOLS)
            for arg in ["result", "checks", "remaining"]:
                sub.add_argument("--" + arg, required=True)
    args = cli.parse_args()
    if args.cmd == "context":
        context(args.preview)
        return
    if args.cmd == "loop":
        print(json.dumps(report_loop(args), ensure_ascii=False))
        return
    if args.cmd == "milestone":
        milestone(args)
        return
    tasks, records = load()
    if args.cmd == "check":
        if args.pr:
            check_pr(args.pr, args.base, tasks, records)
        print(f"OK: {len(tasks)} tasks, {len(records)} records")
        return
    if args.cmd in ("show", "record", "handoff"):
        require(args.id in tasks, f"알 수 없는 작업 ID {args.id}")
        t = tasks[args.id]
        if args.cmd == "show":
            show(t, recorded=t["id"] in records)
        elif args.cmd == "record":
            require(reason(t, records, {}) == "가능", "보류·대기·이미 기록된 항목입니다.")
            record(args, t)
        else:
            handoff(t, records, tasks)
        return
    if getattr(args, "preview", False):
        refs = {}
        print("로컬 미리보기 · 미병합 기록 포함 · 원격 확인 전 착수 금지")
    else:
        refs = remote()
    if args.cmd == "board":
        if args.split:
            split_board(args.split, tasks, records, refs)
            return
        if args.mvp:
            mvp_board(tasks, records, refs)
            return
        for k, t in tasks.items():
            print(
                k,
                t["milestone"],
                t["priority"],
                t["owner"],
                reason(t, records, refs),
                "·",
                t["title"],
            )
        return
    t, active = select(tasks, records, refs, args.owner, getattr(args, "milestone", None))
    if active:
        print("기존 브랜치와 PR을 먼저 확인하세요.", *active)
    if args.cmd == "claim":
        require(t and t["id"] == args.id, "현재 착수 가능한 최우선 작업이 아닙니다.")
        reserve(t, refs["main"], args.accept_assignment)
    if t:
        show(t)
    else:
        print("신규 착수 없음. board에서 대기 사유를 확인하세요.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, subprocess.CalledProcessError) as e:
        raise SystemExit(f"tasks: {e}") from None
