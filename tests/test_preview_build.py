"""BASE-09. Inspect complete Vite outputs, including lazy chunks and public assets."""

import subprocess
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "apps/web"


def build(mode: str, output: Path, *args: str, error: str = "") -> None:
    result = subprocess.run(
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
        capture_output=True,
        text=True,
    )
    if error:
        assert result.returncode != 0 and error in result.stderr, result.stderr
    else:
        assert result.returncode == 0, result.stderr


def test_practice_keeps_mock_and_limits_each_javascript_chunk(tmp_path: Path) -> None:
    practice = tmp_path / "practice"
    build("practice", practice)
    # File bytes before transport compression, including UTF-8 Korean text.
    chunks = {p: p.read_bytes() for p in practice.rglob("*.js")}
    for path, code in chunks.items():
        assert len(code) <= 500_000, (path, len(code))
    vendor = [code for path, code in chunks.items() if path.name.startswith("vendor-")]
    assert vendor and all(b"dev-mock-token" not in code for code in vendor)
    scripts = b"".join(chunks.values())
    assert b"dev-mock-token" in scripts and b"loadDemoOrders" in scripts


def test_verification_has_no_executable_or_copied_assets(tmp_path: Path) -> None:
    output = tmp_path / "verification"
    output.mkdir()
    (output / "companion.html").write_text("stale")
    build("verification", output)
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
    build("typo", tmp_path / "unknown", error="지원하지 않는 빌드 대상")


def test_verification_rejects_companion_and_inline_scripts(tmp_path: Path) -> None:
    # 모듈 검사가 실제 진입점의 verification/index.html 경로를 확인한다.
    root = tmp_path / "verification"
    root.mkdir()
    entry = root / "index.html"
    args = (str(root), "--config", "vite.config.ts")
    entry.write_text("<main>연결 불가</main>")
    build("verification", tmp_path / "out", *args)
    entry.write_text("<script>location.href='/?core'</script>")
    build("verification", tmp_path / "out", *args, error="허용되지 않은 파일")
    (root / "companions.js").write_text("export const unused = 1")
    entry.write_text('<script type="module" src="./companions.js"></script>')
    build("verification", tmp_path / "out", *args, error="허용되지 않은 모듈")
