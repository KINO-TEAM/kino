import json
from dataclasses import replace

import pytest

from fixtures import day_replay as day
from fixtures import store_scenarios as s


@pytest.mark.parametrize("name", s.SCENARIOS)
def test_manual_checkpoints(name):
    times = s.checkpoints(name, "none")
    assert times and list(times) == sorted(set(times))
    for time in times:
        result = s.evaluate(name, "none", day.clock(time))
        assert result["actual"] == result["expected"] is not None
        assert json.loads(json.dumps(result)) == result
    assert s.evaluate(name, "none", day.clock("10:01"))["expected"] is None


def test_visibility_and_independence():
    at = day.clock("19:00")
    rows = s.source("flow-a")
    copies = s.deliver(rows)
    first = copies[0]
    first.signal.data["order_no"] = 999
    assert rows[0].data["order_no"] != 999
    late = at + day.MINUTE
    for change in (
        dict(store="other"),
        dict(at=late),
        dict(committed_at=late),
        dict(committed=False),
    ):
        assert not s.visible([replace(first, signal=replace(first.signal, **change))], at)
    assert not s.visible([replace(first, observed=late)], at)
    assert s.evaluate("flow-a", "none", day.clock("18:50"))["orders"] == list(range(41, 47))


def test_reference_independent(monkeypatch):
    monkeypatch.setattr(s, "deliver", lambda rows: [])
    result = s.evaluate("flow-b", "none", day.clock("19:00"))
    assert result["actual"] != result["expected"]


def test_redelivery_keeps_commit_and_future_visit_private():
    rows = s.deliver(s.source("visit"))
    assert rows[-1].signal == rows[-3].signal
    assert rows[-1].observed == day.clock("19:05")
    assert "V13" not in str(s.evaluate("visit", "none", day.clock("18:55")))
    assert s.evaluate("history", "none", day.clock("18:59"))["pending"] == {}


def test_weekend_uses_saturday_as_its_own_clock():
    assert not s.evaluate("weekend", "none", day.clock("11:59"))["events"]
    assert s.evaluate("weekend", "none", day.clock("12:00"))["actual"][
        "first_order_weekday_hour"
    ] == [6, 12]


def test_thin_is_a_separate_synthetic_item():
    from fixtures import pizza_replay as pizza

    thin = s.source("thin")[-1]
    menu = thin.data["items"][0]["menu_item_id"]
    assert menu not in dict(pizza.RECIPE)
    assert dict(thin.recipe)[menu] == 1


def test_only_delivery_repeats_clean():
    rows = s.source("visit")
    assert [r.id for r in rows].count("clean") == 1
    copies = s.deliver(rows)
    assert [d.signal.id for d in copies].count("clean") == 2
    assert copies[-1].signal is not copies[-3].signal


def test_staff_variants_keep_identical_order_records():
    for name in ("kitchen-two", "shared", "helper"):
        assert s.source(name)[0] == s.source("kitchen-one")[0]
        assert s.evaluate(name, "none", day.clock("19:05"))["orders"] == [1]


def test_visit_links_both_orders_before_redelivery():
    result = s.evaluate("visit", "none", day.clock("18:45"))
    assert result["actual"]["visit_orders"] == {"V12": [1, 2]}
    assert result["actual"]["sides"] == 1
    assert result["actual"]["pizzas"] == 0
    last = s.evaluate("visit", "none", day.clock("19:05"))
    assert last["actual"]["visit_orders"] == {"V12": [1, 2], "V13": []}
    assert "UNKNOWN" in last["pending"]["S2"]


def test_flow_inputs_are_independent_of_manual_answers(monkeypatch):
    for name, expected in (("flow-a", (7, 3, 0)), ("flow-b", (3, 7, 0)), ("flow-c", (0, 0, 4))):
        monkeypatch.setitem(s.FLOW, name, ((0, 0, 0, 0),) * 3)
        point = s.evaluate(name, "none", day.clock("19:00"))
        actual = point["actual"]
        assert actual["pizzas"] == 10
        assert (actual["accepted"], actual["completed"], actual["cancelled"]) == expected
        assert point["expected"] != actual
