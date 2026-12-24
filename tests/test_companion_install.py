import hashlib
import json
import re
import subprocess

import pytest

from apps.web.install.contrast import minimum_contrast
from apps.web.install.trial import trial_build


def test_contrast():
    white = "rgb(255, 255, 255)"
    black = "rgb(0, 0, 0)"
    assert minimum_contrast([(white, black)]) == 21
    assert minimum_contrast([("color(srgb 0 0 0 / 0.5)", white)]) == pytest.approx(3.977, abs=0.001)
    assert minimum_contrast([("rgba(0, 0, 0, 0.5)", white)]) == pytest.approx(3.977, abs=0.001)
    assert minimum_contrast([(black, "rgba(0, 0, 0, 0)", white)]) == 21
    with pytest.raises(AssertionError, match="대상"):
        minimum_contrast([])
    with pytest.raises(AssertionError, match="색상"):
        minimum_contrast([("lab(0 0 0)", white)])


def test_install_bundle():
    with trial_build() as (directory, dist):
        missing = subprocess.run(
            ["node", "serve.mjs"], cwd=directory, capture_output=True, text=True, timeout=5
        )
        assert missing.returncode and "node apps/web/install/build.mjs" in missing.stderr
        subprocess.run(["node", "build.mjs"], cwd=directory, check=True)
        for role in ("owner", "kitchen"):
            root = dist / role
            script = (root / "worker.js").read_text()
            config, version, worker = re.split(r"const version='|';\n", script, maxsplit=2)
            assert version == hashlib.sha256((config + worker).encode()).hexdigest()
            digests = json.loads(config.split("digests=")[1].removesuffix(";"))
            assert digests == {
                ("" if file.name == "index.html" else file.name): ",".join(
                    map(str, hashlib.sha256(file.read_bytes()).digest())
                )
                for file in root.iterdir()
                if file.name != "worker.js"
            }
