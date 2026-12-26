"""SIM-13 bounded dispatch of committed synthetic event references only."""

from dataclasses import dataclass, replace
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class Delivery:
    store: UUID
    event: UUID
    limit: int
    attempts: int = 0
    status: str = "ready"

    def __post_init__(self):
        if (
            type(self.limit) is not int
            or self.limit < 1
            or type(self.attempts) is not int
            or self.attempts < 0
        ):
            raise ValueError("invalid dispatch budget")


class Outbox(Protocol):
    def load(self, store: UUID, event: UUID) -> Delivery | None:
        """Return only committed rows."""
        ...

    def swap(self, before: Delivery, after: Delivery, actor: UUID | None) -> bool:
        """Atomically compare, persist and audit the transition, then release the lock."""
        ...


class Consumer(Protocol):
    def applied(self, store: UUID, event: UUID) -> bool: ...
    def apply_once(self, store: UUID, event: UUID) -> None:
        """Atomically deduplicate by store and event together with the effect."""
        ...


@dataclass(frozen=True)
class Dispatcher:
    store: UUID
    queue: Outbox
    consumer: Consumer
    operators: frozenset[UUID] = frozenset()

    def send(self, event: UUID) -> str:
        return self._deliver(event, None)

    def retry(self, event: UUID, actor: UUID) -> str:
        if actor not in self.operators:
            raise PermissionError
        return self._deliver(event, actor)

    def _deliver(self, event, actor):
        job = self.queue.load(self.store, event)
        if job is None:
            return "absent"
        if (job.store, job.event) != (self.store, event):
            raise PermissionError
        if job.status == "sent":
            return "sent"
        if actor is not None and job.status != "quarantined":
            return job.status
        if job.status == "quarantined" and actor is None:
            return job.status

        def finish(current, status):
            return (
                status
                if self.queue.swap(current, replace(current, status=status), None)
                else "changed"
            )

        if job.status in ("unknown", "quarantined"):
            try:
                if self.consumer.applied(self.store, event):
                    return finish(job, "sent")
            except OSError:
                return finish(job, "quarantined")
        if job.attempts >= job.limit and actor is None:
            return finish(job, "quarantined")
        # Reserve an attempt before I/O. A crash leaves a reconcilable unknown result.
        reserved = replace(job, attempts=job.attempts + 1, status="unknown")
        if not self.queue.swap(job, reserved, actor):
            return "changed"
        try:
            self.consumer.apply_once(self.store, event)
        except ConnectionRefusedError:
            return finish(
                reserved, "retry" if reserved.attempts < reserved.limit else "quarantined"
            )
        except OSError:
            return "unknown"
        return finish(reserved, "sent")
