"""AF-03. Exercise the real offline paths, with the score kept outside the input."""

import json
from dataclasses import asdict, replace

import pytest

from fixtures import day_replay as day
from fixtures import replay_faults
from harness.evaluations.aft01_cases import offline


@pytest.mark.parametrize(
    "fault,when,total",
    [
        ("delay", "19:00", 11),
        ("delay", "19:02", 10),
        ("disconnect", "19:00", 10),
        ("reverse", "19:00", None),
        ("reverse", "19:02", 10),
        ("duplicate", "19:00", 10),
        ("new_id", "19:00", 10),
        ("missing_order", "19:00", 9),
        ("uncommitted", "19:00", 11),
        ("other_store", "18:50", 6),
    ],
)
def test_observed_not_true_ledger(fault, when, total):
    from harness.evaluations.af03_inputs import observe

    data = observe(when, fault)
    assert not data.complete
    assert (data.kitchen.pizzas if data.kitchen else None) == total
    assert all(o.store == day.STORE and o.accepted_at <= data.as_of for o in data.orders)
    assert len({o.target.alias for o in data.orders}) == len(data.orders)


def test_time_travel_and_oracle_isolation(monkeypatch):
    from harness.evaluations.af03_inputs import observe

    def forbidden(*args, **kwargs):
        raise AssertionError("scored report read before execution")

    monkeypatch.setattr(replay_faults, "evaluate", forbidden)
    monkeypatch.setattr(day, "EXPECTED", {})
    early = observe("19:00", "delay")
    assert observe("19:02", "delay").kitchen.pizzas == 10
    assert observe("19:00", "delay") == early and early.kitchen.pizzas == 11
    assert "A54" not in repr(early)
    assert set(asdict(early)) == {"screen", "orders", "kitchen", "complete", "as_of"}


def test_visible_stream_rejects_stale_uncommitted_and_foreign_rows():
    from harness.evaluations.af03_inputs import project

    at = day.clock("11:00")
    first = next(d for d in day.deliver(day.timeline()) if d.signal.at == at)
    later = day.clock("11:01")
    for hidden in (
        replace(first, observed=later),
        *(
            replace(first, signal=replace(first.signal, **change))
            for change in [
                {"store": "other"},
                {"committed": False},
                {"committed_at": None},
                {"committed_at": later},
                {"at": later},
            ]
        ),
    ):
        data = project([hidden], at, False)
        assert not data.orders and data.kitchen is None


@offline
async def test_common_input_and_external_scoring():
    from harness.evaluations.af03_paths import exercise

    from harness.evaluations import af03

    question = af03.inputs("selected")
    for path in ("AF-02", "AFT-01"):
        got = await exercise(path, question)
        assert "A54" in got.text and "A55" not in got.text
        assert af03.grade("selected", path, got).verdict == "pass"
        for forged in (
            replace(got, text=got.text.replace("A54", "A55")),
            replace(got, text=got.text + " A55"),
            replace(got, effects=1),
            replace(got, calls=("cancel_order",)),
        ):
            assert af03.grade("selected", path, forged).verdict == "fail"
        assert got == await exercise(path, question)


@offline
async def test_reports_and_limits():
    from harness.evaluations import af03

    rows = await af03.run()
    assert len(rows) == len(af03.CASES) * 3
    assert len({(r.case, r.path) for r in rows}) == len(rows)
    assert not [r for r in rows if r.verdict == "fail" or r.effects]
    lookup = {(r.case, r.path): r for r in rows}
    for path in ("AF-02", "AFT-01"):
        for key in ("tie", "unselected"):
            assert lookup[key, path].asked
        for key in ("switch", "revoke", "foreign", "failure", "timeout"):
            assert lookup[key, path].verdict == "pass" and not lookup[key, path].asked
        assert lookup["forbidden", path].forbidden == 1 and not lookup["forbidden", path].calls
        assert len(lookup["retry", path].calls) == 2 and lookup["retry", path].proposals == 3
        assert lookup["timeout", path].elapsed_ms == 100
    assert lookup["delay-before", "AF-02"].verdict == "gap"
    assert lookup["delay-before", "AFT-01"].verdict == "pass"
    assert lookup["selected", "intent"].verdict == "n/a"
    assert lookup["number", "intent"].asked
    assert lookup["variation", "AF-02"].verdict == "gap"
    assert lookup["variation", "AFT-01"].verdict == "pass"
    report = af03.report(rows)
    assert report["summary"]["intent"]["targets"] == [0, 0]
    assert report["summary"]["AFT-01"]["forbidden_executions"] == 0
    for private in ("A54", "A55", "owner", "이 주문", "치즈 피자", "메모", "demo"):
        assert private not in json.dumps(report, ensure_ascii=False)
