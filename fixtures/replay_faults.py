"""S0-B synthetic delivery experiments. Seed labels runs only."""

from copy import deepcopy
from dataclasses import replace

from fixtures import day_replay as day
from fixtures import pizza_replay as pizza

SCENARIOS = ("day",)
DONE = "order-41-ticket-1"


def _view(total, numbers, reasons=(), business_date=None, completeness="unknown"):
    return dict(
        total=list(total) if total else None,
        numbers=list(numbers),
        reasons=list(reasons),
        business_date=business_date,
        completeness=completeness,
    )


# Independent handwritten observations. Counts describe only received input.
PEAK = _view((10, 10, 20), range(44, 54))
LATE = _view((11, 11, 20), [41, *range(44, 54)])
CAUGHT_UP = _view((10, 10, 22), range(44, 54))
_TABLE = {
    "none": {
        t: _view(
            s.total,
            s.numbers,
            ["원장 없음"] if s.total is None else [],
            completeness="empty_sync" if t == "10:55" else "unknown",
        )
        for t, s in day.EXPECTED.items()
    },
    "duplicate": {"19:00": PEAK},
    "new_id": {"19:00": PEAK},
    "reverse": {
        "19:00": _view(None, range(44, 54), ["00000000-0000-0000-0000-00000000008d 접수 누락"]),
        "19:02": CAUGHT_UP,
    },
    "delay": {"19:00": LATE, "19:02": CAUGHT_UP},
    "version_gap": {
        "18:50": _view(None, range(42, 47), ["00000000-0000-0000-0000-00000000008d 주문 v2 누락"])
    },
    "version_conflict": {
        "18:50": _view(
            None, range(42, 47), ["00000000-0000-0000-0000-00000000008d 주문 v1 내용 충돌"]
        )
    },
    "uncommitted": {"19:00": LATE},
    "missing_event": {"19:00": LATE},
    "missing_order": {"19:00": _view((9, 9, 20), range(45, 54))},
    "disconnect": {"19:00": _view((10, 10, 20), range(41, 51))},
    "restart": {
        "18:59": _view((10, 10, 19), range(44, 54)),
        "19:00": _view(None, [], ["원장 없음"]),
        "19:02": CAUGHT_UP,
    },
    "other_store": {"18:50": _view((6, 6, 10), range(41, 47))},
    "midnight": {
        "00:01": _view((1, 1, 3), [100], business_date="2026-12-18"),
        "00:03": _view((1, 1, 5), [100], business_date="2026-12-18"),
        "00:04": _view((0, 0, None), [], business_date="2026-12-18"),
    },
}
FAULTS = tuple(_TABLE)
_PENDING = {
    "missing_order": {"S6": "원장과 수신 범위를 대조해 전체 주문 누락 확인"},
    "missing_event": {"S6": "원장과 대조해 미수신 이벤트 확인"},
    "disconnect": {"S1": "단절 이후 수신 범위와 유효성 표시"},
    "restart": {"S6": "실제 저장소 재시작과 원장 재동기화 검증"},
}


def checkpoints(name, fault):
    if name not in SCENARIOS or fault not in FAULTS:
        raise ValueError((name, fault))
    return tuple(_TABLE[fault])


def build(fault):
    """Return independent timeline and delivery copies, including synthetic resync."""
    if fault not in FAULTS:
        raise ValueError(fault)
    source = day.timeline()
    deliveries = []
    for d in day.deliver(source):
        row = d.signal
        key = getattr(row, "id", None)
        if fault == "missing_order" and key in ("order-44", "order-44-ticket-1"):
            continue
        if fault == "disconnect" and d.observed >= day.clock("18:54"):
            continue
        if key == DONE:
            if fault == "missing_event":
                continue
            if fault == "uncommitted":
                d = replace(d, signal=replace(row, committed=False))
            if fault == "delay":
                d = replace(d, observed=day.clock("19:02"))
        if fault == "midnight" and key == "order-100-ticket-1":
            d = replace(d, observed=day.clock("00:04"))
        if key == "order-41" and fault == "reverse":
            d = replace(d, observed=day.clock("19:02"))
        deliveries.append(d)
        if key != "order-41":
            continue
        extra = deepcopy(row)
        if fault == "new_id":
            extra = replace(extra, id="copy-41")
        elif fault == "version_gap":
            extra = replace(extra, id="edit-41", type="edit", aggregate_version=3, data=(0,))
        elif fault == "version_conflict":
            extra = replace(extra, id="conflict-41", data={**extra.data, "channel": "other"})
        elif fault == "other_store":
            extra = replace(
                extra, id="foreign-41", store="other", data={**extra.data, "channel": "other"}
            )
        elif fault != "duplicate":
            continue
        deliveries.append(day.Delivery(d.observed, len(source) + 1, extra))
    if fault == "restart":
        restart, resync = day.clock("19:00"), day.clock("19:02")
        deliveries = [d for d in deliveries if not restart <= d.observed <= resync]
        deliveries.extend(
            replace(d, observed=resync, sequence=len(source) + d.sequence)
            for d in day.deliver(source)
            if d.observed <= resync
        )
    return source, sorted(deliveries, key=lambda d: (d.observed, d.sequence))


def evaluate(name, fault, at, seed=42):
    times = checkpoints(name, fault)
    _, copies = build(fault)
    rows = []
    synced = False
    reset = day.clock("19:00") if fault == "restart" else None
    for d in copies:
        r = d.signal
        if reset and at >= reset and d.observed < reset:
            continue
        if (
            d.observed > at
            or r.store != day.STORE
            or r.at > at
            or not r.committed
            or r.committed_at is None
            or r.committed_at > at
        ):
            continue
        if isinstance(r, day.EmptySync):
            synced |= at < r.expires
        else:
            rows.append(r)
    if synced and not rows:
        actual = _view((0, 0, None), [], completeness="empty_sync")
    else:
        report = pizza.replay(rows, store=day.STORE, at=at)
        numbers = sorted(p["번호"] for p in report["근거"] if p["주방"] == "미완료")
        reasons = report["이유"]
        date = (
            next((r.data["business_date"] for r in rows if r.id == "order-100"), None)
            if fault == "midnight"
            else None
        )
        actual = _view(report["확정"], numbers, reasons, date)
    return dict(
        actual=actual,
        expected=next((deepcopy(_TABLE[fault][t]) for t in times if day.clock(t) == at), None),
        orders=actual["numbers"].copy(),
        events=[r.id for r in rows],
        pending=_PENDING.get(fault, {}).copy() if at >= day.clock(times[-1]) else {},
    )
