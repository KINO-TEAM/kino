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
