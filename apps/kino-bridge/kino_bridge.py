"""Standalone Bridge process entry for a host with an authenticated Core channel."""

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from kino_contracts.bridge import BridgeAttempt, BridgeResult

# The local adapter sees only the copy reference, never a receipt, credential or DB port.
Observe = Callable[[UUID], tuple[UUID, str]]


@dataclass(frozen=True)
class BridgeDevice:
    store: UUID
    device: UUID
    claim: Callable[[BridgeAttempt, bool], bool] | None = None
    submit: Observe | None = None
    inspect: Observe | None = None

    def handle_json(self, raw: bytes, *, lookup: bool) -> bytes:
        result = self.handle(BridgeAttempt.from_wire(raw), lookup=lookup)
        return result.model_dump_json().encode()

    def handle(self, attempt: BridgeAttempt, *, lookup: bool) -> BridgeResult:
        attempt = BridgeAttempt.model_validate(attempt)
        operation = self.inspect if lookup else self.submit
        if (
            type(lookup) is not bool
            or (attempt.store_id, attempt.device_id) != (self.store, self.device)
            or operation is None
            or self.claim is None
            or self.claim(attempt, lookup) is not True
        ):
            raise PermissionError
        # The one-shot claim is committed on Core before entering the driver. No local retries.
        try:
            copy, status = operation(attempt.copy_id)
            if type(copy) is UUID and copy == attempt.copy_id and type(status) is str:
                return BridgeResult(**attempt.model_dump(), status=status)
        except Exception:
            # Never echo driver diagnostics or interpret a lost reply as failure or success.
            pass
        return BridgeResult(**attempt.model_dump(), status="unknown")
