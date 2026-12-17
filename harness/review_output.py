"""Fail closed before forwarding a model response to the PR writer."""

import base64
import re
import sys
from pathlib import Path

from harness.secret_scan import PATTERNS

EXTRA = re.compile(
    r"sk-ant-[a-z0-9_-]{12,}|authorization:bearer[a-z0-9._~-]{12,}"
    r"|discord(?:app)?\.com/api/(?:v\d+/)?webhooks/\d+/",
    re.IGNORECASE,
)


def validate(text: str) -> str:
    text = text.strip()
    if not text or len(text.encode()) > 60000 or "\0" in text:
        raise ValueError("Invalid review size or content")
    compact = "".join(text.split())
    # Never honor the fixture exception used by the source scanner.
    if EXTRA.search(compact) or any(
        pattern.search(text) or pattern.search(compact) for pattern in PATTERNS.values()
    ):
        raise ValueError("Potential secret in review")
    return text


if __name__ == "__main__":
    try:
        review = validate(Path(sys.argv[1]).read_text(encoding="utf-8"))
    except (ValueError, OSError):
        sys.exit("Review blocked: empty, oversized, unreadable or potentially sensitive.")
    print("body=" + base64.b64encode(review.encode()).decode())
