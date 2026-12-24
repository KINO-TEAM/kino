"""Exercise the same PowerShell inventory on synthetic files, never a signed application."""

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "apps/desktop/PackageIntegrity.ps1"


def test_package_integrity(tmp_path: Path) -> None:
    shell = shutil.which("pwsh")
    if not shell:
        pytest.skip("Optional portable PowerShell test host unavailable")
    root = tmp_path / "payload"
    app = root / "resources/app"
    app.mkdir(parents=True)
    exe = root / "KinoPractice.exe"
    exe.write_bytes(b"synthetic")
    entry = app / "main.cjs"
    entry.write_bytes(b"fixture")
    manifest = tmp_path / "manifest.txt"

    def run(mode: str, *args: str, ok: bool = False) -> None:
        proc = subprocess.run(
            [
                shell,
                "-NoProfile",
                "-NonInteractive",
                "-File",
                str(SCRIPT),
                "-Mode",
                mode,
                "-Root",
                str(root),
                "-Manifest",
                str(manifest),
                *args,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert (proc.returncode == 0) == ok, proc.stdout + proc.stderr

    run("Record", ok=True)
    original = manifest.read_bytes()
    digest = hashlib.sha256(original).hexdigest()
    verify = ("Verify", "-ExpectedHash", digest)
    run(*verify, ok=True)
    run("Verify", "-ExpectedHash", "0" * 64)
    manifest.write_bytes(original + b"\n")
    run(*verify)
    manifest.write_bytes(original)
    entry.write_bytes(b"changed")
    run(*verify)
    entry.unlink()
    run(*verify)
    entry.write_bytes(b"fixture")
    for extra in (root / ".extra", app.parent / "app.asar", root / "unexpected.dll"):
        extra.write_bytes(b"synthetic")
        run(*verify)
        extra.unlink()
    empty = root / "empty"
    empty.mkdir()
    run(*verify)
    empty.rmdir()
    outside = tmp_path / "outside"
    entry.rename(outside)
    entry.symlink_to(outside)
    run(*verify)
    entry.unlink()
    entry.hardlink_to(outside)
    run(*verify)
    entry.unlink()
    outside.rename(entry)
    app.rename(tmp_path / "tree")
    app.symlink_to(tmp_path / "tree", target_is_directory=True)
    run(*verify)
    app.unlink()
    (tmp_path / "tree").rename(app)
    run(*verify, ok=True)
    manifest.unlink()
    (app.parent / "app.asar").write_bytes(b"unexpected")
    run("Record")
    assert not manifest.exists()
