"""BASE-09. Inspect complete Vite outputs, including lazy chunks and public assets."""

import subprocess
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "apps/web"


def build(mode: str, output: Path, *args: str) -> int:
    return subprocess.run(
        [
            "node",
            "node_modules/vite/bin/vite.js",
            "build",
            *args,
            "--mode",
            mode,
            "--outDir",
            str(output),
            "--emptyOutDir",
        ],
        cwd=WEB,
        check=False,
    ).returncode


def test_verification_has_no_executable_or_copied_assets(tmp_path: Path) -> None:
    practice = tmp_path / "practice"
    assert build("practice", practice) == 0
    scripts = b"".join(file.read_bytes() for file in practice.rglob("*.js"))
    assert b"dev-mock-token" in scripts and b"loadDemoOrders" in scripts
    output = tmp_path / "verification"
    output.mkdir()
    (output / "companion.html").write_text("stale")
    assert build("verification", output) == 0
    assert list(output.rglob("*")) == [output / "index.html"]
    assert (output / "index.html").read_bytes() == (WEB / "verification/index.html").read_bytes()
    html = (output / "index.html").read_text()
    assert "매장 연결 불가" in html and "default-src 'none'" in html
    for marker in (
        "<script",
        "mock",
        "practice",
        "LocalSession",
        "__kino_core",
        "companion",
        "loadDemoOrders",
        "://",
        ".invalid",
        "00000000-",
    ):
        assert marker not in html
    assert build("typo", tmp_path / "unknown") != 0


def test_verification_rejects_companion_and_inline_scripts(tmp_path: Path) -> None:
    root = tmp_path / "verification"
    root.mkdir()
    entry = root / "index.html"
    args = (str(root), "--config", "vite.config.ts")
    entry.write_text("<main>연결 불가</main>")
    assert build("verification", tmp_path / "out", *args) == 0
    entry.write_text("<script>location.href='/?core'</script>")
    assert build("verification", tmp_path / "out", *args) != 0
    (root / "companions.js").write_text("export const unused = 1")
    entry.write_text('<script type="module" src="./companions.js"></script>')
    assert build("verification", tmp_path / "out", *args) != 0
