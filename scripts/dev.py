"""Portable, project-local tooling. No product processes or credentials."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"
os.environ["UV_PYTHON_INSTALL_DIR"] = str(TOOLS / "python")
os.environ["UV_PYTHON_PREFERENCE"] = "only-managed"
CONFIG = json.loads((ROOT / "harness/toolchain.json").read_text())
# The launcher only drives tools; tests use uv-managed Python from .python-version.
LAUNCHER_MIN_PYTHON = (3, 10)


def run(args: list[str]) -> None:
    print("+ " + " ".join(args), flush=True)
    subprocess.run(args, cwd=ROOT, check=True)


def require_runtime() -> None:
    if sys.version_info < LAUNCHER_MIN_PYTHON:
        minimum = ".".join(map(str, LAUNCHER_MIN_PYTHON))
        raise RuntimeError(
            f"Launcher needs Python {minimum}+; found {sys.version.split()[0]}. "
            "Set KINO_PYTHON to a newer interpreter."
        )
    for tool in ("node", "npm", "git"):
        if not shutil.which(tool):
            raise RuntimeError(f"Missing prerequisite: {tool}")
    version = subprocess.check_output(["node", "--version"], text=True).strip()
    if int(version.lstrip("v").split(".")[0]) != CONFIG["nodeMajor"]:
        raise RuntimeError(f"Node {CONFIG['nodeMajor']} required; found {version}")


def uv() -> list[str]:
    return [str(TOOLS / "uv/bin/uv")]


def pnpm() -> list[str]:
    return ["node", str(TOOLS / "pnpm/node_modules/pnpm/bin/pnpm.cjs")]


def ensure_tools() -> None:
    missing = [p for p in (Path(uv()[0]), Path(pnpm()[1])) if not p.exists()]
    if missing:
        raise RuntimeError("Run ./kino bootstrap first: local uv/pnpm missing")
    for command, expected in ((uv(), CONFIG["uv"]), (pnpm(), CONFIG["pnpm"])):
        output = subprocess.check_output([*command, "--version"], text=True)
        match = re.search(r"\b\d+\.\d+\.\d+\b", output)
        actual = match.group(0) if match else output.strip()
        if actual != expected:
            raise RuntimeError(f"Tool version mismatch: {actual} != {expected}; run bootstrap")


def bootstrap() -> None:
    TOOLS.mkdir(exist_ok=True)
    # Isolated pip target; never changes the user's Python installation or shell profiles.
    run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--upgrade",
            "--target",
            str(TOOLS / "uv"),
            f"uv=={CONFIG['uv']}",
        ]
    )
    run(
        [
            "npm",
            "install",
            "--prefix",
            str(TOOLS / "pnpm"),
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            f"pnpm@{CONFIG['pnpm']}",
        ]
    )
    ensure_tools()
    run([*uv(), "python", "install", CONFIG["python"], "--no-bin"])
    sync()


def sync() -> None:
    for name in ("uv.lock", "pnpm-lock.yaml"):
        if not (ROOT / name).is_file():
            raise RuntimeError(f"Missing {name}; maintainer must generate and review lockfiles")
    run([*uv(), "sync", "--locked"])
    run([*pnpm(), "install", "--frozen-lockfile", "--ignore-scripts"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["bootstrap", "doctor", "check", "format"])
    args = parser.parse_args()
    require_runtime()
    if args.command == "bootstrap":
        bootstrap()
        return
    ensure_tools()
    if args.command == "doctor":
        print(f"Repository: {ROOT}")
        print(f"Launcher Python: {sys.version.split()[0]}")
        print(f"Project Python (uv-managed): {CONFIG['python']}")
        run(["node", "--version"])
        run([*uv(), "--version"])
        run([*pnpm(), "--version"])
        run(["git", "rev-parse", "--show-toplevel"])
        for name in ("uv.lock", "pnpm-lock.yaml"):
            if not (ROOT / name).is_file():
                raise RuntimeError(f"Missing {name}")
        print("OK: harness toolchain. Product/DB not configured.")
        return
    if args.command == "format":
        run([*uv(), "run", "--locked", "ruff", "format", "."])
        run([*pnpm(), "run", "format"])
        return
    sync()
    for command in (
        ["ruff", "check", "."],
        ["ruff", "format", "--check", "."],
        ["pytest", "-q"],
        ["python", "harness/check.py"],
    ):
        run([*uv(), "run", "--locked", *command])
    run([*pnpm(), "run", "format:check"])
    print("PASS: harness checks only; product, RLS and recovery are NOT tested.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
