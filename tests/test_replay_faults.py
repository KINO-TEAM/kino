import json
from dataclasses import replace

import pytest

from fixtures import day_replay as day
from fixtures import pizza_replay as pizza
from fixtures import replay_faults as faults


def point(fault, when):
    return faults.evaluate("day", fault, day.clock(when))


def test_delayed_completion_is_point_in_time():
    before = point("delay", "19:00")
    assert before["actual"]["total"] == [11, 11, 20]
    assert 41 in before["orders"]
    assert "order-41-ticket-1" not in before["events"]
    assert point("delay", "19:02")["actual"]["total"] == [10, 10, 22]
    assert before == point("delay", "19:00")


def test_fixed_tables():
    for fault in faults.FAULTS:
        times = faults.checkpoints("day", fault)
        assert times and tuple(sorted(times, key=day.clock)) == times
        for when in times:
            result = point(fault, when)
            json.dumps(result)
            assert result["actual"] == result["expected"], (fault, when)
        assert point(fault, "12:34")["expected"] is None


def test_filter_before_calculation(monkeypatch):
    at = day.clock("19:00")
    future = at + day.MINUTE
    row = day.source()[0]
    rows = [
        row,
        replace(row, at=future),
        replace(row, committed_at=future),
        replace(row, store="other"),
        replace(row, committed=False),
        row,
    ]
    copies = day.deliver(rows)
    copies[-1] = replace(copies[-1], observed=future)
    monkeypatch.setattr(faults, "build", lambda fault: (rows, copies))
    replay = pizza.replay
    seen = []

    def spy(ledger, **kwargs):
        seen.extend(ledger)
        return replay(ledger, **kwargs)

    monkeypatch.setattr(pizza, "replay", spy)
    assert point("none", "19:00")["events"] == [row.id]
    assert seen == [row]


@pytest.mark.parametrize("fault", faults.FAULTS)
def test_injection(fault):
    source, copies = faults.build(fault)
    assert source == day.timeline()
    rows = [d.signal for d in copies if isinstance(d.signal, pizza.Signal)]
    ids = [r.id for r in rows]
    first = next(r for r in rows if r.id == "order-1")
    first.data["items"][0]["quantity"] = 99
    assert source == day.timeline()
    original = next(r for r in source if getattr(r, "id", None) == "order-41")
    same = [r for r in rows if r.type == pizza.PLACED and r.data["order_no"] == 41]
    if fault in ("duplicate", "new_id"):
        assert len(same) == 2 and all(r.content() == original.content() for r in same)
        assert (same[0].id == same[1].id) == (fault == "duplicate")
        assert same[0].data is not same[1].data
    elif fault == "other_store":
        assert {r.store for r in same} == {"other", day.STORE}
        assert "foreign-41" not in point(fault, "18:50")["events"]
    elif fault == "reverse":
        assert ids.index(faults.DONE) < ids.index("order-41")
    elif fault == "delay":
        done = next(d for d in copies if getattr(d.signal, "id", None) == faults.DONE)
        assert done.signal.at == day.clock("18:54") and done.observed == day.clock("19:02")
    elif fault == "version_gap":
        assert [
            r.aggregate_version
            for r in rows
            if r.aggregate_id == original.aggregate_id and r.type != "ticket"
        ] == [1, 3]
    elif fault == "version_conflict":
        assert same[0].aggregate_version == same[1].aggregate_version
        assert same[0].content() != same[1].content()
    elif fault == "uncommitted":
        assert not rows[ids.index(faults.DONE)].committed
    elif fault == "missing_event":
        assert faults.DONE not in ids and "order-41" in ids
    elif fault == "missing_order":
        assert not any(r.aggregate_id.int == 144 for r in rows)
        result = point(fault, "19:00")["actual"]
        assert not result["reasons"] and result["completeness"] == "unknown"
    elif fault == "disconnect":
        assert copies[-1].observed == day.clock("18:52")
    elif fault == "restart":
        assert ids.count("order-41") == 2
        assert point(fault, "19:00")["events"] == []
        assert "S6" in point(fault, "19:02")["pending"]
    elif fault == "midnight":
        assert copies[-1].signal.at == day.clock("00:03")
        assert copies[-1].observed == day.clock("00:04")
    else:
        assert fault == "none"


@pytest.mark.parametrize("delta", [day.MINUTE / 2, 1440 * day.MINUTE])
def test_only_exact_checkpoint_gets_an_oracle(delta):
    at = day.clock("19:00") + delta
    assert faults.evaluate("day", "delay", at)["expected"] is None


def test_duplicate_respects_observation_time(monkeypatch):
    copies = day.deliver(day.timeline())
    delayed = [
        replace(d, observed=day.clock("18:45"))
        if getattr(d.signal, "id", None) == "order-41"
        else d
        for d in copies
    ]
    monkeypatch.setattr(day, "deliver", lambda rows: delayed)
    assert "order-41" not in point("duplicate", "18:41")["events"]


def test_completeness_needs_observed_evidence():
    assert point("none", "10:54")["actual"]["completeness"] == "unknown"
    assert point("none", "10:55")["actual"]["completeness"] == "empty_sync"
    assert point("none", "11:00")["actual"]["completeness"] == "unknown"
    assert point("missing_order", "19:00")["actual"]["completeness"] == "unknown"
