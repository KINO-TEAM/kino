import json
from copy import deepcopy
from pathlib import Path

import pytest
from kino_contracts.wire import WireFrame
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[3]


def frames():
    return json.loads((ROOT / "fixtures/mvp/wire.json").read_text())


def test_examples():
    for frame in frames():
        assert WireFrame.model_validate_json(json.dumps(frame)).model_dump(mode="json") == frame


@pytest.mark.parametrize(
    "key,value",
    [
        ("schema_version", "2"),
        ("type", "approve"),
        ("approved", True),
        ("focus_epoch", False),
        ("message_id", "42"),
        ("window_id", "고객 메모"),
    ],
)
def test_envelope(key, value):
    reject(frames()[0] | {key: value})


def reject(frame):
    with pytest.raises(ValidationError):
        WireFrame.model_validate_json(json.dumps(frame))


def test_context():
    saved, draft, empty, *_ = frames()
    for frame in (saved, draft, empty):
        payload = frame["payload"]
        for patch in (
            {"message": "고객 주소 원문"},
            {"phone": "개인정보"},
            {"captured_at": "2026-01-01"},
            {"task": None if frame != empty else saved["payload"]["task"]},
        ):
            reject(frame | {"payload": payload | patch})
    del saved["payload"]["entity"]["id"]
    reject(saved)
    draft["payload"]["entity"]["id"] = draft["message_id"]
    reject(draft)


def test_recent_actions():
    frame = deepcopy(frames()[0])
    event = frame["payload"]["recent_actions"][0]
    for patch in (
        {"seconds_ago": -1},
        {"seconds_ago": 301},
        {"seconds_ago": True},
        {"event": "raw"},
        {"event": "x" * 33},
        {"memo": "원문"},
    ):
        frame["payload"]["recent_actions"] = [event | patch]
        reject(frame)
    frame["payload"]["recent_actions"] = [event] * 11
    reject(frame)


def test_g1_g2():
    by_id = {item["message_id"][-3:]: item for item in frames()}
    saved, switched, resumed = by_id["001"], by_id["113"], by_id["114"]
    draft, second = by_id["101"], by_id["115"]
    single = {item["type"]: item for item in frames() if item["type"] != "agent.query"}
    action, result = single["action.request"], single["action.result"]
    response = single["context.response"]
    notice = single["notification"]
    assert notice["payload"]["entity_id"] == single["order.changed"]["payload"]["entity_id"]
    assert saved["payload"]["task"]["sheet_id"] != switched["payload"]["task"]["sheet_id"]
    assert saved["payload"]["task"] == resumed["payload"]["task"]
    for field in ("sheet_id", "draft_revision"):
        assert action["payload"][field] == saved["payload"]["task"][field]
    assert saved["payload"]["entity"] == resumed["payload"]["entity"]
    assert (
        notice["payload"]["entity_id"]
        == switched["payload"]["entity"]["id"]
        != saved["payload"]["entity"]["id"]
    )
    assert action["focus_epoch"] < switched["focus_epoch"] < resumed["focus_epoch"]
    assert result["payload"]["status"] == "rejected"
    assert draft["payload"]["task"]["sheet_id"] != second["payload"]["task"]["sheet_id"]
    assert len(draft["payload"]["recent_actions"]) == 10
    response["payload"]["status"] = "denied"
    reject(response)
    action["payload"]["name"] = "approve"
    reject(action)


def test_generated_client_examples():
    import subprocess
    from tempfile import TemporaryDirectory

    compiler = ROOT / "node_modules/.bin/tsc"
    if not compiler.is_file():
        pytest.skip("Run ./kino bootstrap before testing the generated client")
    with TemporaryDirectory(dir=ROOT / ".venv") as directory:
        source = Path(directory) / "examples.ts"
        source.write_text(
            'import type { components } from "../../packages/api-client/schema";\n'
            'const examples: components["schemas"]["WireFrame"][] = ' + json.dumps(frames()) + ";"
        )
        subprocess.run(
            [
                compiler,
                "--strict",
                "--noEmit",
                "--skipLibCheck",
                "--target",
                "es2022",
                source,
            ],
            check=True,
            timeout=90,
        )


def test_action_requires_version_and_consistent_result():
    action, result = frames()[7:9]
    action["payload"]["target"]["version"] = None
    reject(action)
    result["payload"]["code"] = "ok"
    reject(result)


def test_invalid_hints():
    frame = frames()[0]
    for visible in (["kitchen"], ["order_editor", "order_editor"]):
        frame["payload"]["window"]["visible"] = visible
        reject(frame)
    frame = frames()[0]
    frame["payload"]["device"]["capabilities"] = ["highlight_item"] * 2
    reject(frame)
    frame = frames()[0]
    frame["payload"]["task"]["changed_fields"] = ["quantity"] * 2
    reject(frame)
    request = frames()[3]
    request["payload"]["fields"] = ["quantity"] * 2
    reject(request)


def test_quote_bundle_and_dirty_state():
    saved, _, _, request, response = frames()[:5]
    request["payload"]["fields"] = ["quantity"]
    reject(request)
    saved["payload"]["task"]["dirty"] = False
    reject(saved)
    line = response["payload"]["values"][0]
    line["options"] = [{"option_id": saved["message_id"], "quantity": 2}]
    WireFrame.model_validate(response)
    line["options"] *= 2
    reject(response)
