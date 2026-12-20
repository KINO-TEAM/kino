"""Two local Kino worktrees. Run from the coordinating checkout with ./kino parallel."""

import argparse
import concurrent.futures
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess as sp
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORCA = shutil.which("orca") or "/Applications/Orca.app/Contents/Resources/bin/orca"


def output(p, *cmd):
    return sp.check_output(cmd, cwd=p, text=True).strip()


def git(p, *args):
    return output(p, "git", *args)


def common(p):
    return (p / git(p, "rev-parse", "--git-common-dir")).resolve()


def orca(*args):
    return json.loads(output(ROOT, ORCA, *args, "--environment", "local", "--json"))["result"]


def check_scopes(a, b):
    for path in [*a, *b]:
        if (
            not path
            or Path(path).is_absolute()
            or ".." in Path(path).parts
            or str(Path(path)) != path
            or path == "."
        ):
            raise ValueError(f"Expected relative file or directory: {path}")
    for x in a:
        for y in b:
            if Path(x).is_relative_to(y) or Path(y).is_relative_to(x):
                raise ValueError(f"Shared ownership: {x}, {y}")


def ports(slot):
    return (5173 + slot, 8000 + slot, 54329 + slot)


def available():
    for slot in (1, 2):
        for port in ports(slot):
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", port))


def create(args, base, slot, scope):
    name = f"{args.name}-{slot}"
    branch = "feat/" + name
    if args.git:
        p = ROOT.parent / name
        sp.run(["git", "worktree", "add", "-b", branch, str(p), base], cwd=ROOT, check=True)
    else:
        main = common(ROOT).parent
        orca(
            "worktree",
            "create",
            "--repo",
            "path:" + str(main),
            "--name",
            name,
            "--branch",
            branch,
            "--base-branch",
            base,
            "--setup",
            "skip",
            "--no-parent",
        )
        matches = [
            row
            for row in orca("worktree", "list")["worktrees"]
            if row["hostId"] == "local"
            and row["branch"] in (branch, "refs/heads/" + branch)
            and common(Path(row["path"])) == common(ROOT)
        ]
        if len(matches) != 1:
            raise RuntimeError("Check the new Orca branch before continuing")
        p = Path(matches[0]["path"]).resolve()
    if git(p, "rev-parse", "HEAD") != base or git(p, "branch", "--show-current") != branch:
        raise RuntimeError("Unexpected starting commit or branch")
    lane = dict(
        path=str(p),
        slot=slot,
        scope=scope,
        branch=branch,
        base=base,
        project="kino-lane-" + secrets.token_hex(8),
    )
    with (p / ".env.lane").open("x") as marker:
        json.dump(lane, marker)
    with (p / ".env").open("x") as env:
        env.write(f"KINO_PARALLEL_SLOT={slot}\nKINO_DB_PORT={ports(slot)[2]}\n")
    print("Created", p, ports(slot), flush=True)
    return lane


def both(fn, lanes):
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(fn, lanes))


def setup(lane):
    p = Path(lane["path"])
    for args in (["bootstrap"], ["doctor"], ["db", "migrate"], ["db", "seed"]):
        sp.run(["./kino", *args], cwd=p, check=True)


def verify(lane):
    p = Path(lane["path"])
    if (
        common(p) != common(ROOT)
        or git(p, "branch", "--show-current") != lane["branch"]
        or json.loads((p / ".env.lane").read_text()) != lane
    ):
        raise RuntimeError(f"Worktree identity mismatch: {p}")
    sp.run(["git", "merge-base", "--is-ancestor", lane["base"], "HEAD"], cwd=p, check=True)


def check(lane):
    p = Path(lane["path"])
    files = set()
    for args in (
        ("diff", "--name-only", "--no-renames", "-z", lane["base"], "--"),
        ("ls-files", "--others", "--exclude-standard", "-z"),
    ):
        files.update(sp.check_output(["git", *args], cwd=p, text=True).split("\0")[:-1])
    outside = [x for x in files if not any(Path(x).is_relative_to(y) for y in lane["scope"])]
    if outside:
        raise RuntimeError(f"Outside {p} scope: {outside}")
    return files


def serve(lanes):
    processes = []
    try:
        for lane in lanes:
            for cmd in (
                ["./kino", "api"],
                [
                    "node",
                    ".tools/pnpm/node_modules/pnpm/bin/pnpm.cjs",
                    "--filter",
                    "@kino/web",
                    "dev",
                ],
            ):
                processes.append(sp.Popen(cmd, cwd=lane["path"], start_new_session=True))
        while all(p.poll() is None for p in processes):
            time.sleep(1)
        raise RuntimeError("A server stopped; check the ports and logs")
    except KeyboardInterrupt:
        pass
    finally:
        for proc in processes:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        for proc in processes:
            proc.wait(timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["create", "up", "serve", "check", "status", "dispatch", "down"]
    )
    parser.add_argument("--name", default="kino-pair")
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--git", action="store_true")
    parser.add_argument("--scope", nargs=2)
    parser.add_argument("--task", nargs=2)
    args = parser.parse_args()
    os.umask(0o077)
    store = common(ROOT) / "kino-pair.json"
    if args.action == "create":
        if not args.scope or not re.fullmatch("[a-z][a-z0-9-]{1,40}", args.name):
            parser.error("Pass --scope pathA pathB and a simple lowercase name")
        scopes = [x.split(",") for x in args.scope]
        check_scopes(*scopes)
        base = git(ROOT, "rev-parse", "--verify", "--end-of-options", args.base + "^{commit}")
        if not git(ROOT, "ls-tree", base, "harness/parallel.py"):
            raise RuntimeError("Select a trusted base that includes the parallel harness")
        available()
        with store.open("x") as f:
            lanes = []
            for n, scope in enumerate(scopes, 1):
                lanes.append(create(args, base, n, scope))
                f.seek(0)
                json.dump(lanes, f)
                f.flush()
    lanes = json.loads(store.read_text())
    if len(lanes) != 2:
        raise RuntimeError(f"Incomplete pair; inspect {store}")
    for lane in lanes:
        verify(lane)
        print(
            lane["branch"],
            lane["path"],
            "web/api/db",
            ports(lane["slot"]),
            lane["scope"],
            flush=True,
        )
    if args.action in ("create", "up"):
        both(setup, lanes)
    elif args.action == "serve":
        serve(lanes)
    elif args.action == "down":
        both(lambda x: sp.run(["./kino", "db", "down"], cwd=x["path"], check=True), lanes)
    elif args.action == "check":
        a, b = both(check, lanes)
        if a & b:
            raise RuntimeError(f"Conflict: {a & b}")
        for command in (["./kino", "check"], ["./kino", "db", "test"]):
            both(lambda x, cmd=command: sp.run(cmd, cwd=x["path"], check=True), lanes)
    elif args.action == "dispatch":
        if not args.task:
            parser.error("Pass --task 'task A' 'task B'")
        for lane in lanes:
            if git(Path(lane["path"]), "status", "--porcelain"):
                raise RuntimeError("Dirty workspace")
        for lane, task in zip(lanes, args.task, strict=True):
            prompt = f"[자동검증] {task}\n변경 허용 경로 {lane['scope']}. AGENTS.md 준수. 범위 밖 변경 필요시 KINO_STOP 보고. 커밋·푸시·PR·배포 금지."
            result = orca(
                "agent",
                "launch",
                "--agent",
                "codex",
                "--surface",
                "chat",
                "--worktree",
                "path:" + lane["path"],
                "--prompt",
                prompt,
            )
            print(result["outcome"])


if __name__ == "__main__":
    main()
