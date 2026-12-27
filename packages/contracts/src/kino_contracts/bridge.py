"""BRIDGE-01 references only. A registration UUID identifies one generation."""

import json
from typing import Literal, Self
from uuid import UUID

from pydantic import ConfigDict

from .common import Contract


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("ambiguous bridge message")


class _Device(Contract):
    model_config = ConfigDict(
        strict=True, frozen=True, revalidate_instances="always", hide_input_in_errors=True
    )

    store_id: UUID
    device_id: UUID

    @classmethod
    def from_wire(cls, raw: bytes) -> Self:
        # JSON parsers can silently keep the last of two contradictory status values.
        if type(raw) is not bytes:
            raise ValueError("bridge message required")
        json.loads(raw, object_pairs_hook=_unique)
        return cls.model_validate_json(raw)


class BridgeRegistration(_Device):
    action: Literal["register", "revoke"]


class BridgeCopy(_Device):
    copy_id: UUID


class BridgeQueueItem(BridgeCopy):
    """Not started. There is no attempt to report against."""

    status: Literal["queued", "held"]


class BridgeAttempt(BridgeCopy):
    attempt_id: UUID


class BridgeResult(BridgeAttempt):
    status: Literal["unknown", "waiting", "printed", "failed"]
