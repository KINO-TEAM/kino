"""S0-A fixed synthetic day, local virtual time only."""

import argparse
import heapq
import json
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fixtures import pizza_replay as pizza

STORE = "demo"
SEED = 42
START = datetime(2026, 12, 18, tzinfo=ZoneInfo("Asia/Seoul"))
MINUTE = timedelta(minutes=1)
EMPTY_SYNC_TTL = 5 * MINUTE  # Synthetic example only.


def clock(value):
    parsed = datetime.strptime(value, "%H:%M")
    if parsed.strftime("%H:%M") != value or not ("10:00" <= value or value <= "00:10"):
        raise ValueError(value)
    return START.replace(hour=parsed.hour, minute=parsed.minute) + timedelta(
        days=int(parsed.hour == 0)
    )


CONTEXT = (
    (clock("10:00"), "POS 시작, 총원 2"),
    (clock("10:55"), "영업 시작"),
    (clock("19:05"), "보조 1 합류, 강수"),
    (clock("00:00"), "영업 종료"),
)


def schedule():
    for n in range(1, 41):
        at = clock("11:00") + (n - 1) * 10 * MINUTE
        yield n, at, at + 8 * MINUTE
    early = {41: "18:54", 42: "18:59", 43: "18:59"}
    for n in range(41, 54):
        at = clock("18:40" if n <= 46 else "18:52" if n <= 50 else "18:57")
        done = clock(early[n]) if n in early else clock("19:06") + (n - 44) * MINUTE
        yield n, at, done
    for n in range(54, 100):
        at = clock("19:20") + (n - 54) * 5 * MINUTE
        yield n, at, at + 9 * MINUTE
    yield 100, clock("23:58"), clock("00:03")


def source():
    rows = []
    for n, at, done in schedule():
        order = pizza.placed(f"order-{n}", n, (pizza.NOW - at) // MINUTE, [(pizza.R, "R", 1, ())])
        order = replace(order, at=at, committed_at=at, store=STORE)
        rows.extend([order, replace(pizza.ticket(order, 1, 1), at=done, committed_at=done)])
    return sorted(rows, key=lambda row: row.at)


@dataclass(frozen=True)
class EmptySync:
    store: str
    at: datetime
    committed_at: datetime
    expires: datetime
    committed: bool = True


def timeline():
    rows = source()
    synced = clock("10:55")
    return [EmptySync(STORE, synced, synced, synced + EMPTY_SYNC_TTL), *rows]


@dataclass(frozen=True)
class Delivery:
    observed: datetime
    sequence: int
    signal: pizza.Signal | EmptySync


def deliver(rows):
    return [Delivery(row.at, i, deepcopy(row)) for i, row in enumerate(rows, 1)]


@dataclass(frozen=True)
class Snapshot:
    total: tuple[int, int, int | None] | None
    numbers: tuple[int, ...]


def _deferred_until(row, at):
    # Compare only after observation. The ledger itself records malformed signal times.
    try:
        if row.at > at:
            return row.at
        if row.committed_at is not None and row.committed_at > at:
            return row.committed_at
    except TypeError:
        if isinstance(row, EmptySync):
            raise ValueError("잘못된 빈 동기화 시각") from None
    return None


def snapshot(deliveries, at, store=STORE):
    rows = []
    observed_empty = False
    for delivery in sorted(deliveries, key=lambda d: (d.observed, d.sequence)):
        row = delivery.signal
        if (
            delivery.observed <= at
            and row.store == store
            and row.committed
            and _deferred_until(row, at) is None
        ):
            if isinstance(row, EmptySync):
                observed_empty |= at < row.expires
            else:
                rows.append(row)
    if not rows and observed_empty:
        return Snapshot((0, 0, None), ())
    report = pizza.replay(rows, store=store, at=at)
    return Snapshot(report["확정"], report["대기번호"])


def snapshots(deliveries, times, store=STORE):
    """Yield snapshots in chronological order, admitting each delivery only once."""
    queue = [(d.observed, d.sequence, i, d.signal) for i, d in enumerate(deliveries)]
    heapq.heapify(queue)
    expires = None
    observed_rows = False
    projection = pizza.ReplayLedger(store)
    for at in times:
        added = []
        while queue and queue[0][0] <= at:
            _, sequence, index, row = heapq.heappop(queue)
            if row.store != store or not row.committed:
                continue
            # Wait for event time and commit without inspecting unobserved payloads.
            due = _deferred_until(row, at)
            if due is not None:
                heapq.heappush(queue, (due, sequence, index, row))
                continue
            if isinstance(row, EmptySync):
                expires = max(expires, row.expires) if expires else row.expires
            else:
                added.append(row)
        observed_rows |= bool(added)
        projection.observe(added, at)
        if not observed_rows and expires and at < expires:
            yield ZERO
        else:
            total, numbers = projection.summary()
            yield Snapshot(total if projection.confirmed() else None, numbers)


ZERO = Snapshot((0, 0, None), ())
EXPECTED = {
    "10:00": Snapshot(None, ()),
    "10:54": Snapshot(None, ()),
    "10:55": ZERO,
    "11:00": Snapshot((1, 1, 0), (1,)),
    "11:08": ZERO,
    "17:59": ZERO,
    "18:50": Snapshot((6, 6, 10), (41, 42, 43, 44, 45, 46)),
    "18:55": Snapshot((9, 9, 15), (42, 43, 44, 45, 46, 47, 48, 49, 50)),
    "19:00": Snapshot((10, 10, 20), (44, 45, 46, 47, 48, 49, 50, 51, 52, 53)),
    "19:05": Snapshot((10, 10, 25), (44, 45, 46, 47, 48, 49, 50, 51, 52, 53)),
    "19:15": ZERO,
    "19:25": Snapshot((2, 2, 5), (54, 55)),
    "23:14": ZERO,
    "23:58": Snapshot((1, 1, 0), (100,)),
    "00:00": Snapshot((1, 1, 2), (100,)),
    "00:01": Snapshot((1, 1, 3), (100,)),
    "00:03": ZERO,
    "00:10": ZERO,
}


def compare(when, expected, actual, wrong):
    fields = ("order_count", "pizzas", "oldest_minutes")
    pairs = [("numbers", expected.numbers, actual.numbers)]
    if expected.total is None or actual.total is None:
        pairs.append(("total", expected.total, actual.total))
    else:
        pairs.extend(zip(fields, expected.total, actual.total, strict=True))
    for field, want, got in pairs:
        if want != got:
            command = f".venv/bin/python -m fixtures.day_replay --at {when}"
            return dict(
                time=when,
                field=field,
                expected=want,
                actual=got,
                orders=sorted(set(expected.numbers) ^ set(actual.numbers)),
                command=command + (" --wrong" if wrong else ""),
            )


def run(at=None, wrong=False):
    deliveries = deliver(timeline())
    expected = EXPECTED.copy()
    if wrong:
        expected["18:55"] = Snapshot((9, 9, 15), (41, 43, 44, 45, 46, 47, 48, 49, 50))
    times = {clock(t) for t in expected} | {d.observed for d in deliveries}
    results = {}
    failure = None
    moments = sorted(times) if at is None else [at]
    observations = snapshots(deliveries, moments) if at is None else [snapshot(deliveries, at)]
    for moment, actual in zip(moments, observations, strict=True):
        key = moment.strftime("%H:%M")
        results[key] = asdict(actual)
        if key in expected:
            mismatch = compare(key, expected[key], actual, wrong)
            failure = failure or mismatch
    checked = [k for k in results if k in expected]
    return dict(
        store=STORE,
        seed=SEED,
        date=START.date().isoformat(),
        zone=str(START.tzinfo),
        context=[(t.isoformat(), note) for t, note in CONTEXT if at is None or t <= at],
        results=results,
        checked=checked,
        verified=bool(checked) and failure is None,
        failure=failure,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--at", type=clock, metavar="HH:MM")
    parser.add_argument("--wrong", action="store_true")
    args = parser.parse_args()
    report = run(args.at, args.wrong)
    print(json.dumps(report, ensure_ascii=False))
    raise SystemExit(int(report["failure"] is not None))
