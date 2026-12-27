"""Authenticated wire adapter. Store writes stay inside the workflow service."""

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from kino_contracts.bridge import BridgeAttempt, BridgeResult
from restaurant.workflows.operation_bridge import BridgeService as BridgeService

Call = Callable[[UUID, UUID, bytes], bytes]


@dataclass(frozen=True)
class BridgeChannel:
    """Call an already authenticated channel for one store and registration generation."""

    submit: Call
    inspect: Call

    def __call__(self, attempt: BridgeAttempt, lookup: bool) -> BridgeResult:
        if type(lookup) is not bool:
            raise PermissionError
        call = self.inspect if lookup else self.submit
        payload = BridgeAttempt.model_validate(attempt).model_dump_json().encode()
        return BridgeResult.from_wire(call(attempt.store_id, attempt.device_id, payload))
