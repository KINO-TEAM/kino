"""Generate into memory first so a failed check never edits tracked files."""

import argparse
import json
import subprocess
from pathlib import Path

from kino_contracts.schema import openapi_document

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    source = json.dumps(openapi_document(), ensure_ascii=False, sort_keys=True)
    result = subprocess.run(
        ["node", "scripts/contracts.mjs"],
        cwd=ROOT,
        input=source,
        text=True,
        encoding="utf-8",
        capture_output=True,
    )
    if result.returncode:
        raise SystemExit(result.stderr)
    spec, types = json.loads(result.stdout)
    files = {"packages/contracts/openapi.json": spec, "packages/api-client/schema.ts": types}
    for name, content in files.items():
        path = ROOT / name
        if args.check:
            if not path.is_file() or path.read_bytes() != content.encode():
                raise SystemExit(f"Stale {name}. Run ./kino contracts and commit both outputs.")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode())
    print("Verified contracts" if args.check else "Generated contracts")


if __name__ == "__main__":
    main()
