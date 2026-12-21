import json

import pytest

from fixtures import scenario_replay as cli


def run(capsys, args, code=0):
    assert cli.main(args.split()) == code
    return json.loads(capsys.readouterr().out)


def test_all_matches_each_point(capsys):
    report = run(capsys, "--all")
    assert report == run(capsys, "--all --seed 42")
    assert report["counts"]["FAIL"] == 0
    assert report["counts"]["PENDING"] >= 8
    for row in report["results"]:
        assert row["status"] == "PASS"
        assert run(capsys, row["command"].split("scenario_replay ")[1])["results"] == [row]


def test_visibility_and_duplicates(capsys):
    def point(fault, at="19:00"):
        return run(capsys, f"--fault {fault} --at {at}")["results"][0]

    assert "foreign-41" not in point("other_store", "18:50")["events"]
    for fault in ("delay", "uncommitted"):
        assert "order-41-ticket-1" not in point(fault)["events"]
    assert point("duplicate")["actual"] == point("none")["actual"]
    early = run(capsys, "--scenario helper --at 19:01")
    assert "보조1" not in str(early)
    assert early["counts"]["PASS"] == 0
    assert early["results"][0]["status"] == "PENDING"


def test_wrong_answer_reproduces_first_failure(capsys):
    report = run(capsys, "--fault delay --wrong --seed 9", 1)
    assert report["first_mismatch"] == "19:00"
    row = report["results"][0]
    assert run(capsys, row["command"].split("scenario_replay ")[1], 1)["results"] == [row]
    assert run(capsys, "--fault delay")["counts"]["FAIL"] == 0


@pytest.mark.parametrize(
    "args",
    [
        "--scenario rain --fault delay",
        "--at 9:00",
        "--at 00:11",
        "--all --scenario visit",
        "--fault bogus",
    ],
)
def test_invalid_input(args):
    with pytest.raises(SystemExit) as error:
        cli.main(args.split())
    assert error.value.code == 2


def test_calendar_cutoff_and_observations(capsys):
    early = run(capsys, "--scenario weekend --at 11:59")["results"][0]
    assert early["as_of"] == "2026-12-19T11:59:00+09:00"
    assert early["events"] == []
    midnight = run(capsys, "--fault midnight --at 00:01")["results"][0]
    assert midnight["as_of"] == "2026-12-19T00:01:00+09:00"
    assert midnight["actual"]["business_date"] == "2026-12-18"


def test_earliest_mismatch_uses_real_date(monkeypatch, capsys):
    original = cli.compare

    def mismatch(name, *args):
        row = original(name, *args)
        if name in ("weekday", "weekend"):
            row["status"] = "FAIL"
        return row

    monkeypatch.setattr(cli, "compare", mismatch)
    report = run(capsys, "--all", 1)
    assert report["first_mismatch"] == "19:00"


def test_pending_summary_distinguishes_no_comparison_from_open_work(capsys):
    report = run(capsys, "--fault delay --at 12:34")
    assert report["compared"] == 0
    assert report["pending_counts"] == {"rows": 1, "actions": 0, "stages": 8}
    report = run(capsys, "--scenario visit")
    assert report["compared"] == len(report["results"])
    assert report["pending_counts"] == {"rows": 0, "actions": 2, "stages": 8}
    assert sum(report["pending_counts"].values()) == report["counts"]["PENDING"]


def test_context_checks_do_not_claim_peak_or_weather_inference(capsys):
    weekend = run(capsys, "--scenario weekend")["results"][0]
    assert weekend["actual"]["first_order_weekday_hour"] == [6, 12]
    assert "S4" in weekend["pending"]
    dispatch = run(capsys, "--scenario unassigned")["results"][0]
    assert "강수" not in str(dispatch["pending"])


@pytest.mark.parametrize("mode", ["--list", "--all"])
def test_wrong_explains_required_case(capsys, mode):
    with pytest.raises(SystemExit) as exc:
        cli.main([mode, "--wrong"])
    assert exc.value.code == 2
    assert "--fault delay" in capsys.readouterr().err


def test_fault_actions_are_counted_once_after_observation(capsys):
    report = run(capsys, "--all")
    restart = [r for r in report["results"] if r["fault"] == "restart"]
    assert [list(row["pending"]) for row in restart] == [[], [], ["S6"]]
    assert report["pending_counts"] == {"rows": 0, "actions": 35, "stages": 8}
    assert report["counts"]["PENDING"] == 43
    assert run(capsys, "--fault missing_order --at 12:34")["pending_counts"]["actions"] == 0


def test_first_failure_command_identifies_the_case(capsys):
    report = run(capsys, "--fault delay --wrong", 1)
    assert report["first_mismatch_command"] == report["results"][0]["command"]
