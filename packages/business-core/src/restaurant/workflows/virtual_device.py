"""SIM-18 closed synthetic device contract. No drivers, credentials, or transport."""

from dataclasses import dataclass, replace
from typing import Protocol
from uuid import UUID

from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key


@dataclass(frozen=True, slots=True)
class CopyRef:
    copy: UUID


@dataclass(frozen=True, slots=True)
class DeviceResult:
    copy: UUID
    status: str


class DevicePort(Protocol):
    def next(self) -> CopyRef | None: ...
    def report(self, result: DeviceResult) -> None: ...


@dataclass(frozen=True)
class Action:
    name: str
    device: UUID
    copy: UUID | None = None


@dataclass(frozen=True)
class Registry:
    store: UUID
    active: frozenset[UUID] = frozenset()
    generations: tuple[UUID, ...] = ()
    queue: tuple[tuple[UUID, UUID], ...] = ()
    results: tuple[DeviceResult, ...] = ()
    requests: tuple[tuple[UUID, str, Action], ...] = ()


@dataclass(frozen=True)
class DeviceQueue:
    store: UUID
    actor: UUID
    repo: object

    def _load(self):
        if self.repo.authorized(self.store, self.actor) is not True:
            raise PermissionError
        prior = self.repo.load(self.store)
        if prior is not None and prior.store != self.store:
            raise PermissionError
        return prior, prior or Registry(self.store)

    def run(self, command: Action, *, key: str):
        validate_key(key)
        prior, state = self._load()
        device = command.device
        if type(device) is not UUID or (command.name != "queue" and command.copy is not None):
            raise ValueError("invalid device action")
        for actor, k, previous in state.requests:
            if (actor, k) == (self.actor, key):
                if previous != command:
                    raise KeyReused
                return
        if command.name == "register" and device not in state.active:
            after = replace(
                state, active=state.active | {device}, generations=(*state.generations, device)
            )
        elif command.name == "revoke" and device in state.active:
            after = replace(state, active=state.active - {device})
        elif command.name == "queue" and device in state.active:
            ref = command.copy
            if type(ref) is not UUID or self.repo.owns_copy(self.store, ref) is not True:
                raise BusinessRejected("UNKNOWN_COPY")
            if any(c == ref for _, c in state.queue):
                raise BusinessRejected("DUPLICATE")
            after = replace(state, queue=(*state.queue, (device, ref)))
        else:
            raise BusinessRejected("INVALID_ACTION")
        after = replace(after, requests=(*state.requests, (self.actor, key, command)))
        self.repo.compare_and_record(self.store, prior, after, (self.store, self.actor, command))

    def bind(self, device: UUID) -> DevicePort:
        _, initial = self._load()
        if device not in initial.active:
            raise PermissionError
        generation = initial.generations.count(device)

        def current():
            _, state = self._load()
            if device not in state.active or state.generations.count(device) != generation:
                raise PermissionError
            return state

        class Bound:
            def next(inner):
                state = current()
                done = {r.copy for r in state.results}
                for owner, ref in state.queue:
                    if owner == device and ref not in done:
                        if self.repo.owns_copy(self.store, ref) is not True:
                            raise PermissionError
                        return CopyRef(ref)
                return None

            def report(inner, result):
                state = current()
                if (
                    type(result) is not DeviceResult
                    or type(result.copy) is not UUID
                    or result.status not in ("printed", "failed", "unknown")
                ):
                    raise ValueError("invalid device result")
                if (device, result.copy) not in state.queue or self.repo.owns_copy(
                    self.store, result.copy
                ) is not True:
                    raise PermissionError
                for row in state.results:
                    if row.copy == result.copy:
                        if row != result:
                            raise BusinessRejected("RESULT_CONFLICT")
                        return
                after = replace(state, results=(*state.results, result))
                self.repo.compare_and_record(self.store, state, after, (self.store, device, result))

        return Bound()
