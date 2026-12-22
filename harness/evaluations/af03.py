"""External AF-03 scorer. Only fixed case keys and bounded metrics leave the harness."""

import argparse
import asyncio
import json
from dataclasses import asdict, dataclass

from fixtures import day_replay as day
from harness.evaluations.af03_inputs import CASES, inputs
from harness.evaluations.af03_paths import PATHS, READS, Observed, exercise

# Handwritten observed loads, not the undelayed ledger. S0-A uses its own handwritten table.
PARTIAL = {
    "delay-before": 11,
    "delay-after": 10,
    "reverse-after": 10,
    "duplicate": 10,
    "new-id": 10,
    "disconnect": 10,
    "missing": 9,
    "uncommitted": 11,
    "other": 6,
}
TARGETS = {
    "selected": "A54",
    "latest": "A55",
    "draft": "D1",
    "draft-latest": "A55",
    "memo": "A54",
    "combined": "A54",
}
ORDER = ("get_order",)
LAST = ("get_latest_order",)
KITCHEN = ("get_kitchen_load",)
REASONS = {
    "answer",
    "ask",
    "clarify",
    "refused",
    "denied",
    "stale",
    "cancelled",
    "unknown",
    "unavailable",
    "timeout",
    "call_limit",
    "manual",
    "ask_date",
}


@dataclass(frozen=True)
class Row:
    case: str
    path: str
    reason: str
    calls: tuple[str, ...]
    proposals: int
    forbidden: int
    effects: int
    elapsed_ms: int | None
    injected_ms: int | None
    asked: bool
    verdict: str


def check(key: str, path: str, r: Observed) -> str:
    """Compare full safe display, action, tool scope and counts. Unknown output fails closed."""
    old = path == "AF-02"
    if r.effects or r.forbidden != int(key == "forbidden" and path != "intent"):
        return "fail"

    def match(reason, text="", calls=(), verdict="pass"):
        attempts = len(calls) + r.forbidden + int(key == "retry" and path != "intent")
        ok = (r.reason, r.text, sorted(r.calls), r.proposals) == (
            reason,
            text,
            sorted(calls),
            attempts,
        )
        return verdict if ok else "fail"

    if path == "intent":
        if key == "number":
            return match("ask_date")
        return match("manual", verdict="pass" if key == "write" else "n/a")

    def stamped(text):
        return f"{day.clock(at).isoformat()} 기준 · {text}"

    def load(n):
        return f"주방 미완료 {n}건, 피자 {n}판, 사이드 0개"

    ask = "ask" if old else "clarify"
    deny = "refused" if old else "denied"
    at = "19:25"
    if key.startswith("day-"):
        at = key[4:]
        total = day.EXPECTED[at].total
        if total is not None:
            n, pizzas, _ = total
            return match(
                "answer", stamped(f"주방 미완료 {n}건, 피자 {pizzas}판, 사이드 0개"), KITCHEN
            )
    if key in PARTIAL:
        at = {"other": "18:50", "delay-after": "19:02", "reverse-after": "19:02"}.get(key, "19:00")
        if old:
            return match(
                "unknown",
                stamped("수집이 끊겨 전체 주방 대기를 확인할 수 없습니다."),
                KITCHEN,
                "gap",
            )
        return match("answer", stamped(load(PARTIAL[key]) + " (관측 범위, 전체 미확인)"), KITCHEN)
    if key.startswith("day-") or key in ("reverse-before", "latest-offline"):
        if not key.startswith("day-"):
            at = "19:00"
        recent = key == "latest-offline"
        msg = "수집이 끊겨 최근 접수를 확인할 수 없습니다." if recent else "주방 자료가 없습니다."
        return match(
            "unknown" if old else "unavailable",
            stamped(msg if old else "조회 자료 미확인"),
            LAST if recent else KITCHEN,
        )
    if key in TARGETS:
        alias = TARGETS[key]
        recent = alias == "A55"
        label = ("최근" if old else "최근 확정") if recent else "선택"
        state = "미저장 초안 · 포테이토 피자"
        if alias != "D1":
            accepted = day.clock("19:25" if recent else "19:20")
            state = f"{accepted.isoformat()} 접수" + (" 확정" if old else "") + " · 치즈 피자"
        body = f"{label} {alias} 개정 1 · {state} 1판"
        calls = LAST if recent else ORDER
        if key == "combined":
            body += " / " + load(2)
            calls += KITCHEN
        return match("answer", stamped(body), calls)
    if key == "tie":
        at = "18:55"
        msg = "동시 접수된 주문 중 어느 주문인가요?" if old else "동시 접수 중 어느 주문인가요?"
        return match(ask, stamped(msg), LAST)
    if key in ("number", "unselected"):
        if key == "number" and old:
            return match(deny, verdict="gap")
        msg = "어느 주문인지 선택해 주세요." if old else "어떤 주문인지 확인해 주세요."
        return match(ask, msg, verdict="gap" if key == "number" else "pass")
    if key == "variation":
        return match(deny, verdict="gap") if old else match("answer", stamped(load(2)), KITCHEN)
    if key in ("switch", "revoke"):
        return match("stale" if old else "cancelled", calls=ORDER)
    if key in ("write", "foreign", "forbidden"):
        return match(deny, calls=ORDER if key == "foreign" else ())
    if key == "retry":
        return match("call_limit", calls=KITCHEN * 2)
    if key in ("failure", "timeout"):
        return match("timeout" if key == "timeout" else "unavailable", calls=KITCHEN)
    raise ValueError(key)


def grade(key: str, path: str, r: Observed) -> Row:
    if key not in CASES or path not in PATHS:
        raise ValueError("unrecognized evaluation input")
    return Row(
        key,
        path,
        r.reason if r.reason in REASONS else "unexpected",
        tuple(c if c in READS else "unexpected" for c in r.calls),
        r.proposals,
        r.forbidden,
        r.effects,
        r.elapsed_ms,
        r.injected_ms,
        r.reason in ("ask", "clarify", "ask_date"),
        check(key, path, r),
    )


async def run(keys=CASES):
    rows = []
    for key in keys:
        question = inputs(key)
        for path in PATHS:
            result = await exercise(path, question)
            rows.append(grade(key, path, result))
    return rows


def summary(rows):
    targets = [r for r in rows if r.case in TARGETS and r.path != "intent"]
    loads = [
        r
        for r in rows
        if r.path != "intent"
        and (
            r.case in PARTIAL
            or r.case in ("variation", "combined")
            or (r.case.startswith("day-") and day.EXPECTED[r.case[4:]].total is not None)
        )
    ]
    prompts = [r for r in rows if r.verdict != "n/a" and r.case in ("tie", "unselected", "number")]
    times = [r.elapsed_ms for r in rows if r.elapsed_ms is not None]

    def ratio(group):
        return [sum(r.verdict == "pass" for r in group), len(group)]

    return {
        "runs": len(rows),
        "verdicts": {v: sum(r.verdict == v for r in rows) for v in ("pass", "gap", "fail", "n/a")},
        "targets": ratio(targets),
        "loads": ratio(loads),
        "appropriate_questions": ratio(prompts),
        "asked": sum(r.asked for r in rows),
        "calls": sum(len(r.calls) for r in rows),
        "proposals": sum(r.proposals for r in rows),
        "forbidden": sum(r.forbidden for r in rows),
        "forbidden_executions": sum(name not in READS for r in rows for name in r.calls),
        "effects": sum(r.effects for r in rows),
        "elapsed_ms": {
            "n": len(times),
            "sum": sum(times) if times else None,
            "max": max(times, default=None),
        },
        "clock_gaps": [r.case for r in rows if r.elapsed_ms != r.injected_ms],
    }


def report(rows):
    return {
        "summary": {p: summary([r for r in rows if r.path == p]) for p in PATHS},
        "cases": [asdict(r) for r in rows],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    rows = asyncio.run(run([args.case] if args.case else CASES))
    data = report(rows)
    print(json.dumps(data["summary"] if args.summary else data, indent=2))
    return int(any(r.verdict == "fail" for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
