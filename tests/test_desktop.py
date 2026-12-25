"""Run the isolated practice tests without launching Electron or downloading its runtime."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "apps/desktop"


def test_practice_catalog_session_and_renderer() -> None:
    package = json.loads((DESKTOP / "package.json").read_text())
    assert package["devDependencies"]["electron"] == "45.8.2"
    main = (DESKTOP / "main.cjs").read_text()
    assert "spellcheck: false" in main.split("webPreferences: {", 1)[1].split("}", 1)[0]
    subprocess.run(["node", "desktop-build.mjs"], cwd=ROOT / "apps/web", check=True)
    subprocess.run(["node", "--test", "session.test.mjs"], cwd=DESKTOP, check=True)
    for script in ("main.cjs", "preload.cjs", "smoke.cjs", "transfer.mjs", "stage.mjs"):
        subprocess.run(["node", "--check", script], cwd=DESKTOP, check=True)
    bundle = b"".join(p.read_bytes() for p in (DESKTOP / "dist/ui").rglob("*.js"))
    assert b"desk" in bundle
    for forbidden in (b"dev-mock-token", b"loadDemoOrders", b"__kino_core", b"DEMO-007"):
        assert forbidden not in bundle


def test_desktop_harness_rejects_runtime_import_or_unpinned_electron(tmp_path: Path) -> None:
    from harness.check import desktop_errors

    rules = json.loads((ROOT / "harness/architecture-rules.json").read_text())
    desktop = tmp_path / "apps/desktop"
    desktop.mkdir(parents=True)
    for name in ("main.cjs", "preload.cjs", "session.mjs", "package.json"):
        (desktop / name).write_bytes((DESKTOP / name).read_bytes())
    assert not desktop_errors(tmp_path, rules)
    (desktop / "preload.cjs").write_text('require("node:net")')
    (desktop / "package.json").write_text('{"devDependencies":{"electron":"^45.8.2"}}')
    assert len(desktop_errors(tmp_path, rules)) == 2
