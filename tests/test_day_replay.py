import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from fixtures import day_replay as day
from fixtures import pizza_replay as pizza

ROOT = Path(__file__).resolve().parents[1]


def test_fixed_day_has_one_completion_per_order():
    rows = day.source()
    assert rows == day.source()
    orders = [r for r in rows if r.type == pizza.PLACED]
    tickets = [r for r in rows if r.type == "ticket"]
    assert len(rows) == len({r.id for r in rows}) == 200
    assert [r.data["order_no"] for r in orders] == list(range(1, 101))
    assert len(orders) == 100
    completed = {r.aggregate_id: r.at for r in tickets}
    times = [day.clock("11:08") + i * 10 * day.MINUTE for i in range(40)]
    times += [day.clock("18:54"), day.clock("18:59"), day.clock("18:59")]
    times += [day.clock("19:06") + i * day.MINUTE for i in range(10)]
    times += [day.clock("19:29") + i * 5 * day.MINUTE for i in range(46)]
    times.append(day.clock("00:03"))
    assert [completed[r.aggregate_id] for r in orders] == times
    assert len(tickets) == len({r.aggregate_id for r in orders}) == 100
    assert {r.aggregate_id for r in orders} == {r.aggregate_id for r in tickets}
    for r in orders:
        assert r.data["business_date"] == "2026-12-18"
        assert r.data["fulfillment_type"] == "takeout"
        assert r.data["items"] == [
            dict(menu_item_id=pizza.R, name="R", quantity=1, option_names=[])
        ]
    assert all(p["주방"] == "완료" for p in pizza.replay(rows, at=day.clock("00:10"))["근거"])


def test_boundaries():
    deliveries = day.deliver(day.timeline())
    for when, expected in {
        "10:54": None,
        "10:55": (0, 0, None),
        "11:00": (1, 1, 0),
        "11:08": (0, 0, None),
        "18:53": (10, 10, 13),
        "18:55": (9, 9, 15),
        "19:05": (10, 10, 25),
        "23:58": (1, 1, 0),
        "00:01": (1, 1, 3),
        "00:03": (0, 0, None),
    }.items():
        assert day.snapshot(deliveries, day.clock(when)).total == expected
    assert pizza.replay([])["확정"] is None


def test_only_visible_copies_reach_replay_in_sequence():
    rows = day.source()
    first = day.deliver(rows)[0]
    first.signal.data["items"][0]["name"] = "changed"
    assert rows[0].data["items"][0]["name"] == "R"
    future = day.clock("11:01")
    hidden = [replace(first, observed=future)]
    for change in (
        dict(at=future),
        dict(committed_at=future),
        dict(committed=False),
        dict(store="other"),
    ):
        hidden.append(replace(first, signal=replace(first.signal, **change)))
    with patch.object(pizza, "replay", wraps=pizza.replay) as spy:
        day.snapshot(hidden + [first], day.clock("11:00"))
        assert spy.call_args.args[0] == [first.signal]
        copies = day.deliver(rows)
        day.snapshot(copies[::-1], day.clock("18:40"))
        assert spy.call_args.args[0] == [d.signal for d in copies[:86]]


def test_swapped_number_fails_even_with_equal_totals():
    copies = day.deliver(day.source())
    next(d.signal for d in copies if d.signal.id == "order-42").data["order_no"] = 41
    actual = day.snapshot(copies, day.clock("18:55"))
    assert actual.total == (9, 9, 15)
    assert actual.numbers != day.EXPECTED["18:55"].numbers


def cli(*args):
    result = subprocess.run(
        [sys.executable, "-m", "fixtures.day_replay", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"exit {result.returncode}: {result.stderr}") from exc
    return result.returncode, report


def test_cli_full_and_point_match():
    status, full = cli()
    assert status == 0 and (status, full) == cli()
    assert full["verified"] is True
    for when, expected in day.EXPECTED.items():
        assert full["results"][when] == json.loads(json.dumps(vars(expected)))
    assert cli("--at", "18:55")[1]["results"] == {"18:55": full["results"]["18:55"]}
    code, point = cli("--at", "18:56")
    assert code == 0 and point["checked"] == []
    assert point["verified"] is False
    assert point["results"]["18:56"]["total"] == [9, 9, 16]


def test_bad_checkpoint_is_local_and_reproducible():
    code, report = cli("--wrong")
    assert code == 1
    assert report["verified"] is False
    error = report["failure"]
    assert error["time"] == "18:55" and error["field"] == "numbers"
    assert error["orders"] == [41, 42]
    assert error["expected"] != error["actual"]
    assert error["command"].endswith("--at 18:55 --wrong")
    assert cli("--at", "18:55", "--wrong")[0] == 1
    assert cli("--at", "19:00", "--wrong")[0] == 0


def test_empty_sync_does_not_cover_another_store():
    copies = day.deliver(day.source())
    assert day.snapshot(copies, day.clock("18:55"), "other").total is None
    other = replace(copies[0], signal=replace(copies[0].signal, store="other"))
    assert day.snapshot([other, *copies], day.clock("18:55"), "other").numbers == (1,)
    assert day.snapshot([other, *copies], day.clock("18:55")) == day.EXPECTED["18:55"]


def test_midnight_keeps_original_business_date():
    order, done = day.source()[-2:]
    assert order.data["ordered_at"] == "2026-12-18T23:58:00+09:00"
    assert done.at.isoformat() == "2026-12-19T00:03:00+09:00"
    assert order.aggregate_id == done.aggregate_id
    assert day.run(day.clock("00:01"))["date"] == order.data["business_date"]


def test_every_checkpoint_matches_point_query():
    full = day.run()
    assert full["checked"] == list(day.EXPECTED)
    for when in full["checked"]:
        assert day.run(day.clock(when))["results"][when] == full["results"][when]


def test_empty_sync_visibility_and_expiration():
    at = day.clock("10:59")
    assert day.snapshot([], at).total is None
    sync = day.deliver(day.timeline())[0]
    assert day.snapshot([sync], at) == day.ZERO
    assert day.snapshot([sync], at, "other").total is None
    expires = day.clock("11:00")
    assert day.snapshot([sync], expires).total is None
    for hidden in (
        replace(sync, observed=expires),
        replace(sync, signal=replace(sync.signal, committed=False)),
        replace(sync, signal=replace(sync.signal, committed_at=expires)),
        replace(sync, signal=replace(sync.signal, at=expires)),
    ):
        assert day.snapshot([hidden], at).total is None
    first = day.deliver(day.source())[0]
    other = replace(first, signal=replace(first.signal, store="other"))
    assert day.snapshot([other], day.clock("18:55")).total is None


def test_cli_rejects_invalid_or_out_of_day_minutes():
    for value in ("0:01", "10:0", "24:00", "18:60", "09:59", "00:11", "01:00"):
        result = subprocess.run(
            [sys.executable, "-m", "fixtures.day_replay", "--at", value],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 2 and "--at" in result.stderr and not result.stdout, value


def test_total_alone_causes_failure():
    wrong = replace(day.EXPECTED["18:55"], total=(9, 8, 15))
    with patch.dict(day.EXPECTED, {"18:55": wrong}):
        error = day.run()["failure"]
    assert error["orders"] == []
    assert (error["time"], error["field"], error["expected"], error["actual"]) == (
        "18:55",
        "pizzas",
        8,
        9,
    )


def test_context_appears_only_at_observation():
    opening = ["POS 시작, 총원 2", "영업 시작"]
    evening = [*opening, "보조 1 합류, 강수"]
    for when, notes in (
        ("19:04", opening),
        ("19:05", evening),
        ("23:59", evening),
        ("00:00", [*evening, "영업 종료"]),
    ):
        assert [note for _, note in day.run(day.clock(when))["context"]] == notes


def test_sync_expiry_does_not_consult_future_orders():
    with patch.object(day, "source", return_value=[]):
        only_sync = day.deliver(day.timeline())
    assert day.snapshot(only_sync, day.clock("10:59")) == day.ZERO
    assert day.snapshot(only_sync, day.clock("11:00")).total is None
