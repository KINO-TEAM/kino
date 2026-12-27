from uuid import UUID

import pytest
from kino_contracts.schema import openapi_document
from pydantic import ValidationError


def test_bridge_generated_fields_are_references_only():
    schemas = openapi_document()["components"]["schemas"]
    scope = {"store_id", "device_id"}
    copy = scope | {"copy_id"}
    attempt = copy | {"attempt_id"}
    for name, fields in {
        "BridgeRegistration": scope | {"action"},
        "BridgeCopy": copy,
        "BridgeQueueItem": copy | {"status"},
        "BridgeAttempt": attempt,
        "BridgeResult": attempt | {"status"},
    }.items():
        schema = schemas[name]
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"]) == fields


def test_unstarted_copy_and_unconfirmed_attempt_cannot_be_interchanged():
    from kino_contracts.bridge import BridgeQueueItem, BridgeRegistration, BridgeResult

    store, device, copy, attempt = (UUID(int=i) for i in range(1, 5))
    ref = dict(store_id=store, device_id=device, copy_id=copy)
    for action in ("register", "revoke"):
        registration = BridgeRegistration(store_id=store, device_id=device, action=action)
        assert (
            BridgeRegistration.model_validate_json(registration.model_dump_json()) == registration
        )
    for phase in ("queued", "held"):
        item = BridgeQueueItem(**ref, status=phase)
        with pytest.raises(ValidationError):
            BridgeResult.model_validate_json(item.model_dump_json())
    result = BridgeResult(**ref, attempt_id=attempt, status="unknown")
    assert BridgeResult.model_validate_json(result.model_dump_json()) == result
    with pytest.raises(ValidationError):
        BridgeQueueItem.model_validate_json(result.model_dump_json())
    for extra in ({"status": "confirmed"}, {"amount": 1}, {"content": "sample"}, {"token": "x"}):
        with pytest.raises(ValidationError):
            BridgeResult.model_validate(result.model_dump() | extra)
