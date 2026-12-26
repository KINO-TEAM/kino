"""SIM-35 local synthetic checks only. Never authorize release or start a service."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
CHECKS = json.loads(Path(__file__).with_name("release_checks.json").read_text())
FILES = sorted({path for paths in CHECKS.values() for path in paths})
WIRE = "packages/api-client/wire.test.ts"
SMOKE = "tests/closing_smoke.py"
MANUAL = "tests/test_six_replay.py"
REQUIRED = {
    "apps/web/src/test/sixReplay.test.ts": {
        "SIM-34 Host 없이 수동 혼잡 확인과 홀 주문 접수를 같은 영업일에 재생한다"
    },
    MANUAL: {
        "test_host_evidence",
        "test_manual_order",
        "test_manual_booking",
        "test_manual_price",
        "test_manual_inventory",
        "test_manual_toss",
    },
    "apps/core-api/tests/test_closing_preview.py": {
        "test_access_and_recovery",
        "test_raw_values_never_echo",
    },
}


class Report:
    def __init__(self):
        self.rows = {path: {"passed": 0, "failed": [], "missing": []} for path in FILES}
        self.seen = {path: set() for path in FILES}
        self.errors = []
        self.unmapped = []

    def add(self, path, name, status):
        self.seen[path].add(name)
        if status == "passed":
            self.rows[path]["passed"] += 1
        else:
            self.rows[path][status].append(name)

    def collect(self, root):
        # Read only the freshly generated local report. Do not copy logs or host metadata.
        paths = {path[:-3].replace("/", "."): path for path in FILES if path.endswith(".py")}
        for case in root.iter("testcase"):
            key = case.get("classname", "")
            path = paths.get(key, "apps/web/" + key)
            status = "passed"
            if case.find("error") is not None or case.find("failure") is not None:
                status = "failed"
            elif case.find("skipped") is not None:
                status = "missing"
            name = case.get("name", "?")
            if path not in self.rows:
                self.unmapped.append({"case": name, "status": status})
                self.errors.append("unmapped case")
                continue
            self.add(path, name, status)


def _status(rows):
    if any(row["failed"] for row in rows):
        return "failed"
    if not rows or any(row["missing"] or not row["passed"] for row in rows):
        return "missing"
    return "passed"


def summarize(version, report):
    files = {}
    for path, row in report.rows.items():
        absent = REQUIRED.get(path, set()) - report.seen[path]
        if not report.seen[path]:
            absent.add("not run")
        files[path] = {**row, "missing": row["missing"] + sorted(absent)}
    cards = {card: _status([files[p] for p in paths]) for card, paths in CHECKS.items()}
    unresolved = [card for card, status in cards.items() if status != "passed"]
    return dict(
        synthetic=True,
        version=version,
        files=files,
        unmapped=report.unmapped,
        runner_errors=report.errors.copy(),
        cards=cards,
        manual_rehearsal=cards["SIM-34"],
        real_evidence="미검증",
        release_ready=False,
        unresolved=unresolved + report.errors + ["RELEASE-01"],
    )


def _version():
    def git(*args):
        return subprocess.check_output(["git", *args], text=True, cwd=ROOT).strip()

    return git("rev-parse", "HEAD") + ("-dirty" if git("status", "--porcelain") else "")


def _run(report, name, command, cwd, xml=None):
    try:
        run = subprocess.run(command, cwd=cwd, timeout=300, capture_output=True)
        if run.returncode:
            report.errors.append(name)
        if xml is None:
            report.add(WIRE, "tsc", "failed" if run.returncode else "passed")
        else:
            report.collect(ET.parse(xml))
    except (OSError, subprocess.TimeoutExpired, ET.ParseError):
        report.errors.append(name + " unavailable")


def run_checks():
    version = _version()
    report = Report()
    tools = ROOT / ".tools"
    tools.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=tools) as scratch:
        py = Path(scratch) / "python.xml"
        web = Path(scratch) / "web.xml"
        available = [p for p in FILES if (ROOT / p).is_file()]
        python = [p for p in available if p.endswith(".py") and p != SMOKE]
        browser = [p.removeprefix("apps/web/") for p in available if p.startswith("apps/web/")]
        if python:
            _run(
                report,
                "pytest",
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "-m",
                    "not integration",
                    f"--junitxml={py}",
                    *python,
                ],
                ROOT,
                py,
            )
        if browser:
            _run(
                report,
                "vitest",
                [
                    "node_modules/.bin/vitest",
                    "run",
                    "--reporter=junit",
                    f"--outputFile={web}",
                    *browser,
                ],
                ROOT / "apps/web",
                web,
            )
        if WIRE in available:
            _run(report, "tsc", ["node_modules/.bin/tsc", "-p", "packages/api-client"], ROOT)
    if version != _version() or version.endswith("-dirty"):
        report.errors.append("unfixed revision")
    return summarize(version, report)


if __name__ == "__main__":
    result = run_checks()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if "failed" in result["cards"].values() or result["runner_errors"]:
        raise SystemExit(1)
