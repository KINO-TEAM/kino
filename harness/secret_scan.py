"""Block obvious secrets before they reach Git. Stdlib only so the pre-commit hook stays fast.

Usage: python harness/secret_scan.py --staged   (pre-commit hook, staged content)
       python harness/secret_scan.py --all      (./kino check and CI, tracked + new files)
A line that holds a deliberate fake value may end with the marker `kino-secret-scan: allow`.
"""

import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
ALLOW_MARKER = "kino-secret-scan: allow"
_B = r"(?<![A-Za-z0-9_])"  # token must not continue a longer word, e.g. "disk-..."

PATTERNS = {
    "private key": re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
    "AWS access key": re.compile(_B + r"(?:AKIA|ASIA)[0-9A-Z]{16}" + r"(?![0-9A-Z])"),
    "GitHub token": re.compile(_B + r"(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})"),
    "OpenAI/Anthropic key": re.compile(_B + r"sk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}"),
    "Slack token": re.compile(_B + r"xox[abprs]-[A-Za-z0-9-]{10,}"),
    "Google API key": re.compile(_B + r"AIza[0-9A-Za-z_-]{35}"),
    "Stripe live key": re.compile(_B + r"[sr]k_live_[0-9A-Za-z]{20,}"),
    "Supabase secret key": re.compile(_B + r"sb_secret_[A-Za-z0-9_-]{20,}"),
    "JWT (e.g. Supabase service_role)": re.compile(
        _B + r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
    ),
    "database URL with password": re.compile(
        r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^:\s/@]+:[^@\s]{6,}@"
    ),
}


def blocked_path(path: str) -> str | None:
    """Files that must never be committed even with `git add -f`."""
    name = PurePosixPath(path).name
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "environment file (.env); commit names only in .env.example"
    if name.endswith((".pem", ".key", ".p12", ".pfx")) or name in {"id_rsa", "id_ed25519"}:
        return "key/certificate file"
    return None


def findings(path: str, text: str) -> list[str]:
    result = []
    reason = blocked_path(path)
    if reason:
        result.append(f"{path}: {reason}")
    for number, line in enumerate(text.splitlines(), 1):
        if ALLOW_MARKER in line:
            continue
        for label, pattern in PATTERNS.items():
            if pattern.search(line):
                result.append(f"{path}:{number}: possible {label}")
    return result


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def _decode(data: bytes) -> str | None:
    if b"\0" in data[:8000]:
        return None  # binary
    return data.decode("utf-8", errors="replace")


def scan(staged: bool) -> list[str]:
    if staged:
        names = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
    else:
        names = _git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    result = []
    for path in filter(None, names.decode().split("\0")):
        if staged:
            data = _git("show", f":{path}")
        else:
            file = ROOT / path
            if not file.is_file():
                continue
            data = file.read_bytes()
        text = _decode(data)
        result.extend(findings(path, text if text is not None else ""))
    return result


def main(argv: list[str]) -> int:
    if argv not in (["--staged"], ["--all"]):
        print(__doc__, file=sys.stderr)
        return 2
    problems = scan(staged=argv == ["--staged"])
    for problem in problems:
        print(f"SECRET: {problem}", file=sys.stderr)
    if problems:
        print(
            "Blocked: remove the secret (keep it in the team password manager or your local .env). "
            "If it is a deliberate fake value, end the line with '" + ALLOW_MARKER + "'. "
            "Never bypass with --no-verify. See docs/development.md#secrets",
            file=sys.stderr,
        )
        return 1
    print(f"Secret scan: PASS ({'staged' if argv == ['--staged'] else 'all files'})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
