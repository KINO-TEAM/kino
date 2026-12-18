"""Repository-scoped skills must survive a plain Git checkout for both clients."""

import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "harness/skills"
TEAM = {
    "kino-feature-plan",
    "kino-api-sync",
    "kino-db-migration",
    "kino-pos-e2e",
    "kino-agent-builder",
    "kino-review-fix",
    "kino-doc-sync",
}
EXTERNAL = {
    "frontend-design-deslop",
    "fastapi",
    "webapp-testing",
    "langchain-build-agent",
    "mcp-builder",
}


def test_both_clients_use_one_source_per_skill():
    registry = json.loads((ROOT / "harness/tools.json").read_text())
    sources = {name: SKILLS / name for name in TEAM}
    for item in registry["externalSkills"]:
        if item["name"] in EXTERNAL:
            sources[item["name"]] = ROOT / item["vendoredPath"]
    # Use a shared entry point without the upstream Claude tool grants.
    sources["frontend-design-deslop"] = SKILLS / "frontend-design-deslop"
    assert sources.keys() == TEAM | EXTERNAL
    index = (SKILLS / "README.md").read_text()
    for name, source in sources.items():
        assert source.resolve().is_relative_to(SKILLS)
        entry = source / "SKILL.md"
        assert entry.relative_to(SKILLS).as_posix() in index
        header = entry.read_text().split("---", 2)[1]
        assert f"name: {name}" in header.splitlines()
        assert re.search(r"^description: \S", header, re.M)
        for client in [".agents", ".claude"]:
            link = ROOT / client / "skills" / name
            assert link.is_symlink() and (link / "SKILL.md").samefile(entry), link


@pytest.mark.parametrize("name", sorted(EXTERNAL))
def test_bundled_skill_matches_pin(name):
    registry = json.loads((ROOT / "harness/tools.json").read_text())
    item = next(x for x in registry["externalSkills"] if x["name"] == name)
    assert re.search(r"/tree/[a-f0-9]{40}/", item["source"])
    root = ROOT / item["vendoredPath"]
    assert (root / "LICENSE.txt").is_file() or (root.parent / "LICENSE").is_file()
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if "__pycache__" in path.parts:
            continue
        assert not path.is_symlink()
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    assert digest.hexdigest() == item["treeSha256"], name


@pytest.mark.parametrize(("client", "expected"), [("OrderCreated", 0), ("Order", 1), ("", 2)])
def test_order_contract_probe(client, expected):
    import runpy

    probe = runpy.run_path(str(SKILLS / "kino-api-sync/check_order.py"))["compare"]
    contract = "| `POST /v1/stores/{store_id}/orders` | 주문 생성 | `201` OrderCreated |"
    mock = "function createOrder(body: OrderCreateRequest): OrderCreated {"
    source = (
        f"createOrder(body: OrderCreateRequest): Promise<{client}>; "
        'request<OrderCreated>("/orders",'
    )
    assert probe(contract, source, mock) == expected
