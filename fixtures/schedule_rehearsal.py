"""Test-only clock and schedule. Each preapproved slot belongs to the fixture host.
Restart here means replacing the worker while retaining the same in-memory ledger.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from threading import Lock
from typing import Literal
from uuid import UUID


def _utc(time: datetime) -> datetime:
    if time.utcoffset() is None:
        raise ValueError("missing offset")
    return time.astimezone(UTC)


@dataclass(frozen=True)
class Slot:
    store: UUID
    job: UUID
    due: datetime

    def normalized(self):
        if not isinstance(self.job, UUID) or not isinstance(self.store, UUID):
            raise ValueError("invalid scope")
        return replace(self, due=_utc(self.due))


@dataclass(frozen=True)
class Approval:
    slot: Slot
    actor: UUID
    evidence: UUID


@dataclass(frozen=True)
class Run:
    approval: Approval
    started: datetime
    status: Literal["running", "finished", "unknown"]
    result: str | None = None


class Ledger:
    def __init__(self, approved: Iterable[Approval]):
        self._approved: dict[Slot, Approval] = {}
        for decision in approved:
            slot = decision.slot.normalized()
            if not isinstance(decision.actor, UUID) or not isinstance(decision.evidence, UUID):
                raise ValueError("missing test approval")
            if slot in self._approved:
                raise ValueError("ambiguous approval")
            self._approved[slot] = replace(decision, slot=slot)
        self._runs: dict[Slot, Run] = {}
        self._lock = Lock()
        self._stopped = False

    def history(self, store: UUID) -> tuple[Run, ...]:
        with self._lock:
            return tuple(run for slot, run in self._runs.items() if slot.store == store)

    def stop(self) -> None:
        with self._lock:
            self._stopped = True

    def dispatch(self, slot: Slot, now: datetime, simulate: Callable[[Slot], str]) -> Run | None:
        key = slot.normalized()
        # Late execution and approval expiry are outside this synthetic scenario.
        start = _utc(now)
        with self._lock:
            approval = self._approved.get(key)
            if not approval or start < key.due:
                return None
            if key in self._runs:
                return self._runs[key]
            if self._stopped:
                return None
            pending = Run(approval, start, "running")
            self._runs[key] = pending

        # Keep the reservation even on an unexpected error. Only explicit
        # timeout is part of this rehearsal. Other errors fail the test.
        outcome = replace(pending, status="unknown")
        try:
            result = simulate(key)
            if not isinstance(result, str) or not result:
                raise ValueError("missing synthetic result")
            outcome = replace(pending, status="finished", result=result)
        except TimeoutError:
            pass
        finally:
            with self._lock:
                self._runs[key] = outcome
        return outcome


@dataclass(frozen=True)
class Worker:
    ledger: Ledger
    simulate: Callable[[Slot], str]

    def tick(self, slot: Slot, now: datetime) -> Run | None:
        return self.ledger.dispatch(slot, now, self.simulate)
