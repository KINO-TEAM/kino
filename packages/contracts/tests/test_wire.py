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
    (
        saved,
        draft,
        _,
        _,
        response,
        _,
        _,
        action,
        result,
        _,
        notice,
        _,
        _,
        switched,
        resumed,
        second,
    ) = frames()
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

    with TemporaryDirectory(dir=ROOT) as directory:
        source = Path(directory) / "examples.ts"
        source.write_text(
            'import type { components } from "../packages/api-client/schema";\n'
            'const examples: components["schemas"]["WireFrame"][] = ' + json.dumps(frames()) + ";"
        )
        subprocess.run(
            [
                ROOT / "node_modules/.bin/tsc",
                "--strict",
                "--noEmit",
                "--skipLibCheck",
                "--target",
                "es2022",
                source,
            ],
            check=True,
        )


def test_action_requires_version_and_consistent_result():
    action, result = frames()[7:9]
    action["payload"]["target"]["version"] = None
    reject(action)
    result["payload"]["code"] = "ok"
    reject(result)
