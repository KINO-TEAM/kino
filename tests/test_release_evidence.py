import xml.etree.ElementTree as ET

from fixtures.release_evidence import CHECKS, REQUIRED, Report, summarize

VERSION = "a" * 40
FILE = "tests/test_six_replay.py"


def test_every_fixed_card_has_an_installed_check():
    from pathlib import Path

    expected = {
        "CLOSE-02",
        "CLOSE-03",
        "POS-03",
        "FIELD-02",
        "WIRE-01",
        "WIRE-02",
        "GUI-01",
        "OVEN-01",
        "TRACE-01",
    } | {f"SIM-{n:02}" for n in range(1, 36)}
    assert CHECKS.keys() == expected
    for checks in CHECKS.values():
        assert checks and all(Path(path).is_file() for path in checks)


def test_failed_rows_survive_later_passes_and_skips_are_missing():
    report = Report()
    report.collect(
        ET.fromstring("""
    <testsuite>
      <testcase classname="tests.test_six_replay" name="a"><failure/></testcase>
      <testcase classname="tests.test_six_replay" name="b"><error/></testcase>
      <testcase classname="tests.test_six_replay" name="c"><skipped/></testcase>
      <testcase classname="tests.test_six_replay" name="d"/>
      <testcase classname="src/test/sixReplay.test.ts" name="web"/>
    </testsuite>""")
    )
    result = summarize(VERSION, report)
    row = result["files"][FILE]
    assert (
        row["failed"] == ["a", "b"]
        and set(row["missing"]) == {"c", *REQUIRED[FILE]}
        and row["passed"] == 1
    )
    assert result["manual_rehearsal"] == "failed"
    assert result["cards"]["SIM-34"] == "failed"
    assert result["cards"]["SIM-33"] == "missing"
    assert set(result["unresolved"]) >= {"SIM-33", "SIM-34"}
    assert result["version"] == VERSION


def test_all_synthetic_success_still_cannot_supply_real_evidence():
    report = Report()
    for paths in CHECKS.values():
        for path in paths:
            for name in REQUIRED.get(path, {"ok"}):
                report.add(path, name, "passed")
    complete = summarize(VERSION, report)
    assert set(complete["cards"].values()) == {"passed"}
    assert complete["manual_rehearsal"] == "passed"
    assert complete["real_evidence"] == "미검증"
    assert "RELEASE-01" in complete["unresolved"]
    assert complete["synthetic"] and not complete["release_ready"]
    report.errors.append("pytest")
    assert "pytest" in summarize(VERSION, report)["unresolved"]


def test_no_results_or_just_web_cannot_confirm_manual_rehearsal():
    report = Report()
    assert summarize(VERSION, report)["manual_rehearsal"] == "missing"
    report.add("apps/web/src/test/sixReplay.test.ts", "web", "passed")
    assert summarize(VERSION, report)["manual_rehearsal"] == "missing"
    report.add(FILE, "x", "passed")
    assert summarize(VERSION, report)["manual_rehearsal"] == "missing"
    report.add(FILE, "x", "missing")
    assert summarize(VERSION, report)["manual_rehearsal"] == "missing"


def test_unmapped_failure_is_not_lost_if_a_runner_changes_its_class_names():
    report = Report()
    report.collect(
        ET.fromstring(
            '<testsuite><testcase classname="unknown" name="drift"><error/></testcase></testsuite>'
        )
    )
    result = summarize(VERSION, report)
    assert result["unmapped"] == [{"case": "drift", "status": "failed"}]
    assert "unmapped case" in result["unresolved"]


def test_stopped_or_malformed_runner_cannot_report_a_success(tmp_path):
    from fixtures.release_evidence import _run

    report = Report()
    _run(report, "vitest", [str(tmp_path / "absent")], tmp_path, tmp_path / "missing.xml")
    result = summarize(VERSION, report)
    assert "vitest unavailable" in result["unresolved"]
    assert result["manual_rehearsal"] == "missing"
