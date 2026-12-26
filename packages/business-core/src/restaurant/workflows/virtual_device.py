"""SIM-18 closed synthetic device contract. No drivers, credentials, or transport."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Protocol
from uuid import UUID, uuid4

from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key


@dataclass(frozen=True, slots=True)
class CopyRef:
    copy: UUID


@dataclass(frozen=True, slots=True)
class DeviceResult:
    copy: UUID
    status: str


@dataclass(frozen=True, slots=True)
class CopyProgress:
    """Server-side projection only. The printer still receives only a CopyRef."""

    copy: UUID
    device: UUID | None
    attempt: UUID | None
    status: str


class QueueConflict(RuntimeError):
    """The compare-and-record operation lost to a newer queue revision."""


class DevicePort(Protocol):
    def reserve(self) -> CopyRef | None: ...
    def check_pending(self, ref: CopyRef) -> None: ...
    def next(self) -> CopyRef | None: ...
    def report(self, result: DeviceResult) -> None: ...


@dataclass(frozen=True)
class Action:
    name: str
    device: UUID
    copy: UUID | None = None
    from_device: UUID | None = None


@dataclass(frozen=True)
class Registry:
    store: UUID
    active: frozenset[UUID] = frozenset()
    generations: tuple[UUID, ...] = ()
    queue: tuple[tuple[UUID, UUID], ...] = ()
    results: tuple[DeviceResult, ...] = ()
    requests: tuple[tuple[UUID, str, Action], ...] = ()
    held: frozenset[UUID] = frozenset()
    attempts: tuple[tuple[UUID, UUID], ...] = ()


@dataclass(frozen=True)
class DeviceQueue:
    store: UUID
    actor: UUID
    repo: object
    new_attempt: Callable[[], UUID] = uuid4

    def _load(self):
        if self.repo.authorized(self.store, self.actor) is not True:
            raise PermissionError
        prior = self.repo.load(self.store)
        if prior is not None and prior.store != self.store:
            raise PermissionError
        return prior, prior or Registry(self.store)

    def progress(self, copy: UUID) -> CopyProgress:
        _, state = self._load()
        if type(copy) is not UUID or self.repo.owns_copy(self.store, copy) is not True:
            raise PermissionError
        device = next((d for d, ref in state.queue if ref == copy), None)
        if device is None:
            return CopyProgress(copy, None, None, "not_queued")
        result = next((r for r in state.results if r.copy == copy), None)
        if result is None:
            return CopyProgress(copy, device, None, "held" if copy in state.held else "queued")
        attempt = next((a for ref, a in state.attempts if ref == copy), None)
        return CopyProgress(copy, device, attempt, result.status)

    def run(self, command: Action, *, key: str):
        validate_key(key)
        prior, state = self._load()
        device = command.device
        if (
            type(device) is not UUID
            or (command.name not in ("queue", "transfer") and command.copy is not None)
            or (command.name != "transfer" and command.from_device is not None)
            or (command.name == "transfer" and type(command.from_device) is not UUID)
        ):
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
            # Re-registering the device cannot implicitly resume its former queue.
            started = {r.copy for r in state.results}
            held = {c for d, c in state.queue if d == device and c not in started}
            after = replace(state, active=state.active - {device}, held=state.held | held)
        elif command.name in ("queue", "transfer") and device in state.active:
            ref = command.copy
            if type(ref) is not UUID or self.repo.owns_copy(self.store, ref) is not True:
                raise BusinessRejected("UNKNOWN_COPY")
            if command.name == "transfer":
                if (
                    command.from_device in state.active
                    or (command.from_device, ref) not in state.queue
                    or ref not in state.held
                    or any(r.copy == ref for r in state.results)
                ):
                    raise BusinessRejected("NOT_TRANSFERABLE")
                queue = tuple((device if c == ref else d, c) for d, c in state.queue)
                after = replace(state, queue=queue, held=state.held - {ref})
            else:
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
                    if owner == device and ref not in done and ref not in state.held:
                        if self.repo.owns_copy(self.store, ref) is not True:
                            raise PermissionError
                        return CopyRef(ref)
                return None

            def reserve(inner):
                state = current()
                ref = inner.next()
                if not ref:
                    return None
                if any(r.copy == ref.copy for r in state.results):
                    return None
                pending = DeviceResult(ref.copy, "unknown")
                attempt = self.new_attempt()
                if type(attempt) is not UUID or any(a == attempt for _, a in state.attempts):
                    raise BusinessRejected("INVALID_ATTEMPT")
                after = replace(
                    state,
                    results=(*state.results, pending),
                    attempts=(*state.attempts, (ref.copy, attempt)),
                )
                try:
                    self.repo.compare_and_record(
                        self.store, state, after, (self.store, device, pending, attempt)
                    )
                except QueueConflict:
                    return None
                return ref

            def check_pending(inner, ref):
                state = current()
                if (
                    type(ref) is not CopyRef
                    or (device, ref.copy) not in state.queue
                    or self.repo.owns_copy(self.store, ref.copy) is not True
                ):
                    raise PermissionError
                if not any(
                    r.copy == ref.copy and r.status in ("unknown", "waiting") for r in state.results
                ):
                    raise BusinessRejected("NOT_PENDING")

            def report(inner, result):
                state = current()
                if (
                    type(result) is not DeviceResult
                    or type(result.copy) is not UUID
                    or result.status not in ("printed", "failed", "unknown", "waiting")
                ):
                    raise ValueError("invalid device result")
                if (
                    (device, result.copy) not in state.queue
                    or result.copy in state.held
                    or self.repo.owns_copy(self.store, result.copy) is not True
                ):
                    raise PermissionError
                prior = next((r for r in state.results if r.copy == result.copy), None)
                if prior is None:
                    raise BusinessRejected("NOT_STARTED")
                if prior == result:
                    return
                if prior.status not in ("unknown", "waiting"):
                    raise BusinessRejected("RESULT_CONFLICT")
                after = replace(
                    state, results=(*(r for r in state.results if r.copy != result.copy), result)
                )
                self.repo.compare_and_record(self.store, state, after, (self.store, device, result))

        return Bound()


class SyntheticPrinter(Protocol):
    def submit(self, ref: CopyRef) -> DeviceResult: ...
    def inspect(self, ref: CopyRef) -> DeviceResult: ...


def _observe(port, ref, operation):
    status = "unknown"
    try:
        answer = operation(ref)
        if type(answer) is DeviceResult and answer.copy == ref.copy:
            if answer.status == "paper_empty":
                status = "failed"
            elif answer.status in ("waiting", "printed", "failed"):
                status = answer.status
    except OSError:
        pass
    result = DeviceResult(ref.copy, status)
    port.report(result)
    return result


def dispatch(port: DevicePort, printer: SyntheticPrinter) -> DeviceResult | None:
    """Reserve before submitting. A lost response never returns a copy to the queue."""
    ref = port.reserve()
    return None if ref is None else _observe(port, ref, printer.submit)


def reconcile(port: DevicePort, printer: SyntheticPrinter, ref: CopyRef) -> DeviceResult:
    port.check_pending(ref)
    return _observe(port, ref, printer.inspect)
