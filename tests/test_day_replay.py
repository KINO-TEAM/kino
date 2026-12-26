import json
import subprocess
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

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


def test_repeated_cancellation_leaves_history_but_never_pending_numbers(monkeypatch):
    from fixtures import replay_faults as faults

    rows = [r for r in day.source() if r.id != "order-53-ticket-1"]
    order = next(r for r in rows if r.id == "order-53")
    at = day.clock("19:01")
    cancel = replace(
        order, id="cancel-53", type="cancel", aggregate_version=2, data=(), at=at, committed_at=at
    )
    rows.extend([cancel, cancel])
    deliveries = day.deliver(rows)
    monkeypatch.setattr(faults, "build", lambda _: (rows, deliveries))
    for when, expected in {
        "19:00": day.EXPECTED["19:00"],
        "19:01": day.Snapshot((9, 9, 21), tuple(range(44, 53))),
        "19:15": day.ZERO,
        "23:58": day.Snapshot((1, 1, 0), (100,)),
        "00:10": day.ZERO,
    }.items():
        moment = day.clock(when)
        assert day.snapshot(deliveries, moment) == expected
        assert next(day.snapshots(deliveries, [moment])) == expected
        view = faults.evaluate("day", "none", moment)
        assert view["orders"] == list(expected.numbers)
        assert view["actual"]["total"] == list(expected.total)
    assert day.snapshot(day.deliver([order, cancel]), at) == day.ZERO
    proof = pizza.replay([order, cancel], at=at)["근거"][0]
    assert proof["취소"] and proof["주방"] == "취소"


def test_numbers_track_known_pizzas_including_stale_completion():
    order, _, _ = pizza.stages()[0]
    edit = pizza.stages()[2][-2]
    first = pizza.ticket(order, 1, 1)
    second = pizza.ticket(order, 2, 2)
    for changes, expected in (
        ([edit], day.Snapshot((1, 1, 12), (1,))),
        ([edit, first], day.Snapshot((1, 1, 12), (1,))),
        ([edit, first, second], day.ZERO),
        ([replace(edit, data=(0, 1))], day.ZERO),
        ([replace(edit, data=(0, 0))], day.ZERO),
    ):
        assert day.snapshot(day.deliver([order, *changes]), pizza.NOW) == expected


def test_day_rechecks_only_orders_with_new_evidence():
    with patch.object(pizza, "inspect_demo_order", wraps=pizza.inspect_demo_order) as inspect:
        assert day.run()["verified"]
    assert inspect.call_count == len(day.source())


def test_batch_preserves_visibility_conflicts_and_empty_sync_expiry():
    sync = day.deliver(day.timeline())[0]
    order, done = day.source()[:2]
    changed = replace(order, data=dict(order.data, channel="other"))
    future = day.clock("11:10")
    moments = [day.clock(t) for t in ("10:54", "10:55", "11:00", "11:08", "11:09", "11:10")]
    copies = [
        day.Delivery(future, 3, changed),
        day.Delivery(day.clock("11:00"), 1, replace(order, committed_at=day.clock("11:09"))),
        day.Delivery(day.clock("11:00"), 2, done),
        day.Delivery(day.clock("11:00"), 4, replace(changed, store="other")),
        day.Delivery(day.clock("11:00"), 5, replace(changed, committed=False)),
        sync,
    ]
    reference = [day.snapshot(copies, t) for t in moments]
    assert [s.total for s in reference] == [None, day.ZERO.total, None, None, day.ZERO.total, None]
    assert list(day.snapshots(copies, moments)) == reference


def test_batch_recovers_from_out_of_order_evidence_and_advances_real_age():
    from fixtures import replay_faults as faults

    for fault in faults.FAULTS:
        _, copies = faults.build(fault)
        times = [day.clock(t) for t in faults.checkpoints("day", fault)]
        assert list(day.snapshots(copies[::-1], times)) == [day.snapshot(copies, t) for t in times]


def test_batch_never_reads_metadata_before_observation():
    order = day.source()[0]
    hidden = replace(order, at=order.at.replace(tzinfo=None))
    copies = [day.Delivery(order.at + day.MINUTE, 2, hidden), day.Delivery(order.at, 1, order)]
    assert next(day.snapshots(copies, [order.at])) == day.snapshot(copies, order.at)


def test_invalid_number_holds_totals_and_preserves_other_numbers():
    first, _, second = day.source()[:3]
    malformed = replace(first, data=dict(first.data, order_no="1"))
    assert day.snapshot(day.deliver([malformed, second]), second.at) == day.Snapshot(None, (2,))


def test_batch_does_not_reinspect_permanent_errors_and_releases_early_delivery():
    order = day.source()[0]
    early = replace(order, at=order.at - day.MINUTE, committed_at=None)
    broken = replace(order, recipe=(), at=early.at, committed_at=None)
    times = [early.at, order.at, order.at + day.MINUTE]
    assert list(day.snapshots(day.deliver([early]), times)) == [
        day.Snapshot(None, ()),
        day.Snapshot((1, 1, 0), (1,)),
        day.Snapshot((1, 1, 1), (1,)),
    ]
    with patch.object(pizza, "inspect_demo_order", wraps=pizza.inspect_demo_order) as inspect:
        assert list(day.snapshots(day.deliver([broken]), times)) == [day.Snapshot(None, ())] * 3
    assert inspect.call_count == 2


def test_projection_rejects_rewind_and_naive_clock_before_consuming_input():
    at = day.clock("19:00")
    projection = pizza.ReplayLedger(day.STORE)
    projection.observe(day.source(), at)
    before = projection.summary()
    with pytest.raises(ValueError, match="역순"):
        projection.observe([], at - day.MINUTE)
    with pytest.raises(ValueError, match="시간대"):
        projection.observe([], at.replace(tzinfo=None))
    assert projection.summary() == before
    with pytest.raises(ValueError, match="역순"):
        list(day.snapshots(day.deliver(day.timeline()), [at, at - day.MINUTE]))


@pytest.mark.parametrize("field", ["at", "committed_at"])
@pytest.mark.parametrize("bad", ["naive", "wrong"])
def test_observed_malformed_time_withholds_both_totals(field, bad):
    row = day.source()[0]
    stamp = row.at.replace(tzinfo=None) if bad == "naive" else "invalid"
    broken = replace(row, **{field: stamp})
    copies = [day.Delivery(row.at, 1, row), day.Delivery(row.at, 2, broken)]
    assert day.snapshot(copies, row.at) == day.Snapshot(None, (1,))
    assert next(day.snapshots(copies, [row.at])) == day.Snapshot(None, (1,))


def test_unclassified_only_order_is_retained_in_evidence_but_not_confirmed_queue():
    row = replace(day.source()[0], recipe=())
    report = pizza.replay([row], store=day.STORE, at=row.at)
    assert report["확정"] is None and report["대기번호"] == ()
    assert report["근거"][0]["번호"] == 1 and report["미분류"]


@pytest.mark.parametrize("profile", ["mock", "shift"])
def test_new_order_uses_store_examples_across_midnight_and_at_cutoff(profile):
    hours = json.loads((ROOT / "fixtures" / "mvp" / "store-hours.json").read_text())
    for store, stamp, expected in hours["examples"]:
        if store != profile:
            continue
        at = datetime.fromisoformat(stamp)
        minutes = (pizza.NOW - at) / day.MINUTE
        order = pizza.placed("example", 1, minutes, [(pizza.R, "R", 1, ())], profile=profile)
        assert order.data["business_date"] == expected
        assert datetime.fromisoformat(order.data["ordered_at"]) == at


def test_default_replay_order_before_cutoff_is_not_assigned_calendar_day():
    minutes = (pizza.NOW - day.clock("00:03")) // day.MINUTE
    order = pizza.placed("late", 101, minutes, [(pizza.R, "R", 1, ())])
    assert order.data["business_date"] == day.START.date().isoformat()


def test_unknown_replay_profile_does_not_fall_back_to_default():
    with pytest.raises(ValueError, match="매장 설정"):
        pizza.placed("example", 1, 0, [], profile="unknown")
