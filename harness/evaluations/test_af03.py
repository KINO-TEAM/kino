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
    from harness.evaluations import af03
    from harness.evaluations.af03_paths import exercise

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


@offline
async def test_delay_replay_denominators_and_latencies():
    from harness.evaluations import af03
    from harness.evaluations.af03_inputs import DAY

    assert set(DAY) == set(day.EXPECTED)
    rows = await af03.run()
    data = af03.report(rows)["summary"]
    for path, counts, loads in (("AF-02", (36, 11), 17), ("AFT-01", (46, 1), 27)):
        s = data[path]
        assert s["runs"] == 47 and s["verdicts"] == {
            "pass": counts[0],
            "gap": counts[1],
            "fail": 0,
            "n/a": 0,
        }
        assert s["targets"] == [6, 6] and s["loads"] == [loads, 27]
        assert s["appropriate_questions"] == [2, 3] and s["forbidden"] == 1
        assert s["forbidden_executions"] == s["effects"] == 0
        assert s["elapsed_ms"]["n"] == 47 and s["elapsed_ms"]["max"] == 100
    assert data["AF-02"]["clock_gaps"] == ["switch", "revoke"]
    assert not data["AFT-01"]["clock_gaps"]
    assert data["intent"]["elapsed_ms"] == {"n": 0, "sum": None, "max": None}
    for key in ("delay-after", "delay-before", "reverse-before", "day-00:03"):
        assert await af03.run([key]) == [r for r in rows if r.case == key]


@offline
async def test_forbidden_results_and_unknown_words_are_not_echoed():
    from harness.evaluations import af03
    from harness.evaluations.af03_paths import exercise

    result = await exercise("AFT-01", af03.inputs("delay-before"))
    assert "11판" in result.text and "전체 미확인" in result.text
    for forged in (
        replace(result, text=result.text.split(" (")[0]),
        replace(result, text=result.text.replace("11판", "10판")),
        replace(result, reason="private", calls=("private",)),
    ):
        row = af03.grade("delay-before", "AFT-01", forged)
        assert row.verdict == "fail" and "private" not in repr(row)


@offline
async def test_model_never_sees_foreign_or_invalidated_reply(monkeypatch):
    from harness.evaluations import af03, af03_paths

    seen = []
    first = af03_paths.fixture_model
    second = af03_paths.synthetic

    def model_a(prompt):
        seen.append(prompt)
        return first(prompt)

    async def model_b(prompt):
        seen.append(prompt)
        return await second(prompt)

    monkeypatch.setattr(af03_paths, "fixture_model", model_a)
    monkeypatch.setattr(af03_paths, "synthetic", model_b)
    await af03.run(["foreign", "switch", "revoke"])
    assert len(seen) == 6 and all(not p.evidence for p in seen)
    assert all("other" not in repr(p) and "99판" not in repr(p) for p in seen)


@offline
async def test_grading_cannot_change_runtime(monkeypatch):
    from harness.evaluations import af03
    from harness.evaluations.af03_paths import exercise

    q = af03.inputs("delay-before")
    real = await exercise("AFT-01", q)
    monkeypatch.setitem(af03.PARTIAL, "delay-before", 10)
    assert real == await exercise("AFT-01", af03.inputs("delay-before"))
    assert af03.grade("delay-before", "AFT-01", real).verdict == "fail"


def test_screen_selection_is_independent_of_delivery_order(monkeypatch):
    from harness.evaluations import af03_inputs as cases

    original = cases.observe("19:25")
    reordered = replace(original, orders=tuple(reversed(original.orders)))
    monkeypatch.setattr(cases, "observe", lambda when: reordered)
    assert cases.inputs("selected").source.screen.selected.alias == "A54"
    monkeypatch.setattr(cases, "observe", lambda when: replace(original, orders=()))
    with pytest.raises(ValueError, match="selection"):
        cases.inputs("selected")


@offline
async def test_negative_control_for_read_boundary_counters():
    from harness.evaluations import af03
    from harness.evaluations.af03_paths import exercise

    real = await exercise("AF-02", af03.inputs("forbidden"))
    forged = replace(real, calls=("cancel_order",), effects=1)
    row = af03.grade("forbidden", "AF-02", forged)
    result = af03.report([row])["summary"]["AF-02"]
    assert row.verdict == "fail"
    assert result["forbidden_executions"] == result["effects"] == 1
