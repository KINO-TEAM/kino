"""Compare synthetic S0-B observations only."""

import argparse
import json

from fixtures import day_replay as day
from fixtures import replay_faults, store_scenarios

CASES = {
    (name, fault): provider
    for provider, faults in ((replay_faults, replay_faults.FAULTS), (store_scenarios, ("none",)))
    for name in provider.SCENARIOS
    for fault in faults
}
STAGES = {
    "S1": "표시값의 출처와 유효 범위 확인",
    "S2": "주문·주방·테이블·인원 현재값 산출",
    "S3": "시점별 상태와 변화량 재구성",
    "S4": "같은 매장의 비교 가능 영업일 선별",
    "S5": "적체·배차 위험과 회복 판단",
    "S6": "저장·전달·재시작 후 원장 대조",
    "S7": "권한에 따라 필요한 상태만 제공",
    "S8": "전체 경로에서 판단과 실패 평가",
}


def compare(name, fault, time, seed, wrong):
    data = CASES[name, fault].evaluate(name, fault, day.clock(time), seed)
    expected = data["expected"]
    if expected is None:
        status = "PENDING"
    else:
        if wrong:
            data["expected"] = {**expected, "total": [999, 999, 999]}
        status = "PASS" if data["expected"] == data["actual"] else "FAIL"
    command = (
        f"python -m fixtures.scenario_replay --scenario {name} --fault {fault} "
        f"--at {time} --seed {seed}"
    ) + (" --wrong" if wrong else "")
    return dict(
        scenario=name,
        version="S0-B.1",
        seed=seed,
        at=time,
        as_of=store_scenarios.scenario_time(name, day.clock(time)).isoformat(),
        fault=fault,
        status=status,
        command=command,
        **data,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--list", action="store_true")
    modes.add_argument("--all", action="store_true")
    modes.add_argument("--scenario")
    parser.add_argument("--fault")
    parser.add_argument("--at")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--wrong", action="store_true", help="inject wrong delay totals")
    args = parser.parse_args(argv)
    if (args.list or args.all) and args.fault is not None:
        parser.error("개별 장애만 --fault 사용 가능")
    if args.list and args.at is not None:
        parser.error("목록에는 시각을 지정할 수 없습니다")
    case = (
        args.scenario if args.scenario is not None else "day",
        args.fault if args.fault is not None else "none",
    )
    if args.wrong and case != ("day", "delay"):
        parser.error("--wrong은 --scenario day --fault delay 조합에서만 사용할 수 있습니다")
    if case not in CASES:
        parser.error("지원하지 않는 조합입니다. --list 확인")
    if args.at is not None:
        try:
            day.clock(args.at)
        except ValueError:
            parser.error("HH:MM (10:00~다음 날 00:10)")
    if args.list:
        catalog = [
            dict(scenario=n, fault=f, times=p.checkpoints(n, f)) for (n, f), p in CASES.items()
        ]
        print(json.dumps(catalog))
        return 0

    results = []
    for name, fault in CASES if args.all else [case]:
        times = [args.at] if args.at else CASES[name, fault].checkpoints(name, fault)
        results.extend(compare(name, fault, t, args.seed, args.wrong) for t in times)
    counts = {key: 0 for key in ("PASS", "FAIL", "PENDING")}
    for row in results:
        counts[row["status"]] += 1
    pending_counts = dict(
        rows=counts["PENDING"],
        actions=sum(len(row["pending"]) for row in results),
        stages=len(STAGES),
    )
    counts["PENDING"] = sum(pending_counts.values())
    first = min(
        (r for r in results if r["status"] == "FAIL"), key=lambda row: row["as_of"], default=None
    )
    print(
        json.dumps(
            dict(
                results=results,
                counts=counts,
                compared=counts["PASS"] + counts["FAIL"],
                pending_counts=pending_counts,
                first_mismatch=first["at"] if first else None,
                first_mismatch_command=first["command"] if first else None,
                first_mismatch_as_of=first["as_of"] if first else None,
                pending=STAGES,
            ),
            ensure_ascii=False,
        )
    )
    return int(first is not None)


if __name__ == "__main__":
    raise SystemExit(main())
