"""S0-B synthetic observations. Weekend queries use the corresponding Saturday clock."""

from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from fixtures import day_replay as day
from fixtures import pizza_replay as pizza

THIN = "00000000-0000-0000-0000-000000000005"
FLOW_TIMES = ("18:50", "18:55", "19:00")
# Open pizzas, arrivals, tickets, cancellations since 18:50.
FLOW = {
    "flow-a": ((6, 0, 0, 0), (9, 4, 1, 0), (10, 7, 3, 0)),
    "flow-b": ((14, 0, 0, 0), (12, 2, 4, 0), (10, 3, 7, 0)),
    "flow-c": ((14, 0, 0, 0), (12, 0, 0, 2), (10, 0, 0, 4)),
}
# Input logs, one observation per timestamp.
INPUTS = {
    "kitchen-one": ("주방1",),
    "kitchen-two": ("주방2",),
    "shared": ("주방1+홀겸임1",),
    "helper": ("주방1", "보조1 합류"),
    "weekday": ("주방1",),
    "weekend": ("주방1",),
    "clear": ("맑음",),
    "rain": ("비",),
    "humidity": ("습도50%", "습도80%"),
    "requested": ("가게배달 요청",),
    "unassigned": ("가게배달 미배정 확인",),
    "assigned": ("가게배달 배정완료",),
    "platform": ("플랫폼 자체배달",),
    "dispatch-unknown": ("배차 미확인",),
    "dough-count": ("반죽 실사10",),
    "depletion": ("반죽 실사10", "예상소진8"),
    "batch": ("반죽 실사10", "추가반죽5"),
    "ripening": ("추가반죽5", "숙성 미확인"),
    "thin": ("반죽 실사10",),
    "receipt": ("입고 미확인",),
}
# Independent handwritten observations and pizza counts at each check.
ORACLE = {
    "kitchen-one": ("주방1", 2),
    "kitchen-two": ("주방2", 2),
    "shared": ("주방1+홀겸임1", 2),
    "helper": ("주방1", 2, "보조1 합류", 2),
    "weekday": ("주방1", 2),
    "weekend": ("주방1", 2),
    "clear": ("맑음", 2),
    "rain": ("비", 2),
    "humidity": ("습도50%", 2, "습도80%", 2),
    "requested": ("가게배달 요청", 2),
    "unassigned": ("가게배달 미배정 확인", 2),
    "assigned": ("가게배달 배정완료", 2),
    "platform": ("플랫폼 자체배달", 2),
    "dispatch-unknown": ("배차 미확인", 2),
    "dough-count": ("반죽 실사10", None),
    "depletion": ("반죽 실사10", None, "예상소진8", None),
    "batch": ("반죽 실사10", None, "추가반죽5", None),
    "ripening": ("추가반죽5", None, "숙성 미확인", None),
    "thin": ("반죽 실사10", 1),
    "receipt": ("입고 미확인", None),
}
HISTORY = ("history", "small", "today", "offline", "zero", "staff-change")
VISIT = ("18:30", "18:35", "18:40", "18:45", "18:50", "18:55", "19:00", "19:05")
SCENARIOS = (*FLOW, *INPUTS, "visit", *HISTORY)
STAFF = ("kitchen-one", "kitchen-two", "shared", "helper", "weekday", "weekend")
WEATHER = ("clear", "rain", "humidity")
DISPATCH = ("requested", "unassigned", "assigned", "platform", "dispatch-unknown")


def checkpoints(name, fault):
    if fault != "none" or name not in SCENARIOS:
        raise ValueError((name, fault))
    if name in FLOW:
        return FLOW_TIMES
    if name == "visit":
        return VISIT
    if name == "weekend":
        return ("12:00",)
    if name in HISTORY:
        return ("19:00",)
    return ("19:00", "19:05")[: len(ORACLE[name]) // 2]


@dataclass(frozen=True)
class Observation:
    id: str
    data: object
    at: datetime
    committed_at: datetime
    store: str = day.STORE
    committed: bool = True
    table: int | None = None
    visit_id: str | None = None
    order_no: int | None = None


def note(label, data, at):
    return Observation(label, data, at, at)


def order(n, at, qty=1, label="R", menu=pizza.R):
    return replace(
        pizza.placed(f"order-{n}", n, (pizza.NOW - at) // day.MINUTE, [(menu, label, qty, ())]),
        committed_at=at,
    )


def flow(name):
    if name == "flow-a":
        return [r for r in day.source() if day.clock("18:40") <= r.at <= day.clock("19:00")]
    rows = [order(n, day.clock("18:40")) for n in range(1, 15)]
    if name == "flow-b":
        rows.extend(order(n, day.clock(t)) for n, t in enumerate(("18:52", "18:52", "18:57"), 15))
        for i in range(7):
            at = day.clock("18:54" if i < 4 else "18:59")
            rows.append(replace(pizza.ticket(rows[i], 1, 1), at=at, committed_at=at))
    else:
        for i in range(4):
            at = day.clock("18:54" if i < 2 else "18:59")
            rows.append(
                replace(
                    rows[i],
                    id=f"cancel-{i}",
                    type="cancel",
                    aggregate_version=2,
                    data=None,
                    at=at,
                    committed_at=at,
                )
            )
    return sorted(rows, key=lambda r: r.at)


def visit():
    a, b, c, d, e, f, g = map(day.clock, VISIT[:-1])
    main = order(1, b, 2)
    side = order(2, d, 1, "파스타", pizza.PASTA)
    for placed in (main, side):
        placed.data["fulfillment_type"] = "dine_in"

    def table(label, text, at, visit_id="V12", order_no=None):
        return Observation(label, text, at, at, table=2, visit_id=visit_id, order_no=order_no)

    return [
        table("start", "T2 V12 시작", a),
        main,
        table("main-link", "피자 주문 연결", b, order_no=1),
        replace(pizza.ticket(main, 1, 1), at=c, committed_at=c),
        side,
        table("side-link", "사이드 주문 연결", d, order_no=2),
        table("exit", "T2 V12 퇴점", e),
        table("clean", "T2 V12 정리", f),
        table("next", "T2 V13 시작", g, "V13"),
    ]


def history(name):
    rows = []
    for weeks, count in zip(range(8, 0, -1), (4, 4, 4, 6, 6, 8, 8, 9), strict=True):
        if name == "small" and weeks > 2:
            continue
        at = day.clock("19:00") - timedelta(weeks=weeks)
        if weeks == 1 and name == "zero":
            count = 0
        offline = weeks == 1 and name == "offline"
        staff = 2 if weeks == 1 and name == "staff-change" else 1
        rows.append(
            note(
                f"week-{weeks}",
                [None if offline else count, staff, "POS 단절" if offline else "POS 정상영업"],
                at,
            )
        )
    if name == "today":
        rows.append(note("current", [12, 1, "POS 정상영업"], day.clock("19:00")))
    return rows


def scenario_time(name, at):
    """Map the S0-A virtual day to the Saturday immediately after it for weekend."""
    return at + timedelta(days=1) if name == "weekend" else at


def source(name):
    times = checkpoints(name, "none")
    if name in FLOW:
        return flow(name)
    if name == "visit":
        return visit()
    if name in HISTORY:
        return history(name)
    rows = [
        note(f"context-{i}", v, scenario_time(name, day.clock(t)))
        for i, (v, t) in enumerate(zip(INPUTS[name], times, strict=True))
    ]
    if name in STAFF + WEATHER + DISPATCH:
        main = order(1, rows[0].at, 2)
        if name in DISPATCH:
            main.data["fulfillment_type"] = "delivery"
        rows.insert(0, main)
    if name == "thin":
        thin = order(1, rows[0].at, 1, "씬피자", THIN)
        rows.append(replace(thin, recipe=(*thin.recipe, (THIN, 1))))
    return rows


def deliver(rows):
    copies = day.deliver(rows)
    for row in rows:
        if isinstance(row, Observation) and row.store == day.STORE and row.id == "clean":
            copies.append(day.Delivery(day.clock("19:05"), len(copies) + 1, deepcopy(row)))
    return copies


def visible(deliveries, at):
    return [
        d.signal
        for d in sorted(deliveries, key=lambda d: (d.observed, d.sequence))
        if d.observed <= at
        and d.signal.store == day.STORE
        and d.signal.committed
        and d.signal.at <= at
        and d.signal.committed_at is not None
        and d.signal.committed_at <= at
    ]


def actual(name, rows, at):
    signals = [r for r in rows if isinstance(r, pizza.Signal)]
    notes = [r for r in rows if isinstance(r, Observation)]
    if name in HISTORY:
        return {"samples": [[r.at.isoformat(), *r.data] for r in notes]}
    total = pizza.replay(signals, at=at)["확정"]
    result = {"pizzas": total[1] if total else None}
    if name in FLOW:
        kinds = [r.type for r in signals if r.at > day.clock("18:50")]
        result.update(
            open=total[0] if total else None,
            accepted=kinds.count(pizza.PLACED),
            completed=kinds.count("ticket"),
            cancelled=kinds.count("cancel"),
        )
    else:
        result["inputs"] = [r.data for r in notes if r.order_no is None]
        if name == "visit":
            # Raw visit references only. No inference about payment or occupancy.
            result["visit_orders"] = {
                key: [n.order_no for n in notes if n.visit_id == key and n.order_no is not None]
                for key in dict.fromkeys(n.visit_id for n in notes if n.table == 2)
            }
            result["sides"] = sum(
                item["quantity"]
                for r in signals
                if r.type == pizza.PLACED
                for item in r.data["items"]
                if item["menu_item_id"] == pizza.PASTA
            )
        if name in ("weekday", "weekend"):
            result["first_order_weekday_hour"] = (
                [signals[0].at.isoweekday(), signals[0].at.hour] if signals else None
            )
        if name == "thin":
            result["menu"] = signals[0].data["items"][0]["name"] if signals else None
    return result


def expected(name, i):
    if name in FLOW:
        n, a, b, c = FLOW[name][i]
        return dict(open=n, pizzas=n, accepted=a, completed=b, cancelled=c)
    if name in HISTORY:
        dates = ("10-23", "10-30", "11-06", "11-13", "11-20", "11-27", "12-04", "12-11")
        samples = [
            [f"2026-{date}T19:00:00+09:00", n, 1, "POS 정상영업"]
            for date, n in zip(dates, (4, 4, 4, 6, 6, 8, 8, 9), strict=True)
        ]
        if name == "small":
            samples = samples[-2:]
        if name == "today":
            samples.append(["2026-12-18T19:00:00+09:00", 12, 1, "POS 정상영업"])
        if name == "offline":
            samples[-1][1:] = [None, 1, "POS 단절"]
        if name == "zero":
            samples[-1][1] = 0
        if name == "staff-change":
            samples[-1][2] = 2
        return dict(samples=samples)
    if name == "visit":
        logs = ["T2 V12 시작", "T2 V12 퇴점", "T2 V12 정리", "T2 V13 시작", "T2 V12 정리"]
        return dict(
            inputs=logs[: max(1, i - 2)],
            visit_orders={
                "V12": [] if i == 0 else [1] if i < 3 else [1, 2],
                **({"V13": []} if i >= 6 else {}),
            },
            pizzas=(None, 2, 0, 0, 0, 0, 0, 0)[i],
            sides=int(i >= 3),
        )
    values = ORACLE[name]
    result = dict(inputs=list(values[: 2 * i + 1 : 2]), pizzas=values[2 * i + 1])
    if name in ("weekday", "weekend"):
        result["first_order_weekday_hour"] = [5, 19] if name == "weekday" else [6, 12]
    if name == "thin":
        result["menu"] = "씬피자"
    return result


def pending(name):
    if name in HISTORY:
        return {
            "S4": {
                "history": "8일 중앙값 6판",
                "small": "표본 부족 표시",
                "today": "오늘 제외",
                "offline": "단절 제외",
                "zero": "확인된 0건 포함",
                "staff-change": "인원 변경 분리",
            }[name]
        }
    if name == "visit":
        return {
            "S2": "피자 0판과 사이드 대기 1개를 분리하고 결제 UNKNOWN 유지",
            "S3": "과거 정리 재전송에도 V13 유지",
        }
    if name in FLOW:
        return {"S3": "접수·완료·취소를 구분해 추세 판단"}
    if name in ("weekday", "weekend"):
        return {"S4": "요일과 시간대가 유사한 영업일 기준과 비교"}
    if name in STAFF:
        return {"S3": "인력 변화로 자동 완료하지 않음"}
    if name in WEATHER:
        return {"S5": "강수와 습도만으로 배달 지연을 단정하지 않음"}
    if name in DISPATCH:
        return {"S2": "배달 주체와 배차 근거를 구분하고 미확인을 미배정으로 해석하지 않음"}
    return {"S3": "실사와 예상량 구분, 숙성·입고·씬 도우 사용량 추정 금지"}


def evaluate(name, fault, at, seed=42):
    times = tuple(map(day.clock, checkpoints(name, fault)))
    moment = scenario_time(name, at)
    rows = visible(deliver(source(name)), moment)
    return dict(
        actual=actual(name, rows, moment),
        expected=expected(name, times.index(at)) if at in times else None,
        orders=[
            r.data["order_no"]
            for r in rows
            if isinstance(r, pizza.Signal) and r.type == pizza.PLACED
        ],
        events=[r.id for r in rows],
        pending=pending(name) if at >= times[-1] else {},
    )
