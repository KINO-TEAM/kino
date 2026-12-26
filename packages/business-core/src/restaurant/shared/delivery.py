"""Dispatch committed references. Bare UUIDs are reserved for the SIM-13 interface."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from restaurant.shared.clock import Clock, to_utc


@dataclass(frozen=True)
class Event:
    store: UUID
    event: UUID
    aggregate: UUID
    version: int

    def __post_init__(self):
        if not all(isinstance(v, UUID) for v in (self.store, self.event, self.aggregate)):
            raise ValueError("invalid event reference")
        if type(self.version) is not int or self.version < 1:
            raise ValueError("invalid aggregate version")


@dataclass(frozen=True)
class Reminder:
    store: UUID
    reservation: UUID
    revision: int
    recipient: UUID
    due: datetime

    def __post_init__(self):
        if not all(isinstance(v, UUID) for v in (self.store, self.reservation, self.recipient)):
            raise ValueError("invalid reminder reference")
        if type(self.revision) is not int or self.revision < 1:
            raise ValueError("invalid reservation revision")
        object.__setattr__(self, "due", to_utc(self.due))


@dataclass(frozen=True)
class Key:
    consumer: str
    purpose: str
    target: UUID | tuple[UUID, int, UUID]


@dataclass(frozen=True)
class Scope:
    """Trusted route. The optional limit applies only to previously unregistered work.

    history reads the committed aggregate from version one, including delivered rows.
    reminder reads the latest authorized revision for the recipient, or None on
    cancellation or revoked permission. Both readers must release locks on return.
    """

    consumer: str
    purpose: str
    clock: Clock
    lease: timedelta
    history: Callable[[UUID, UUID], Iterable[Event]] | None = None
    reminder: Callable[[UUID, Key], Reminder | None] | None = None
    limit: int | None = None

    def __post_init__(self):
        if not self.consumer.strip() or not self.purpose.strip() or self.lease <= timedelta(0):
            raise ValueError("invalid delivery scope")
        if self.limit is not None and (type(self.limit) is not int or self.limit < 1):
            raise ValueError("invalid initial budget")

    def key(self, ref: Event | Reminder) -> Key:
        if isinstance(ref, Event):
            return Key(self.consumer, self.purpose, ref.event)
        return Key(self.consumer, self.purpose, (ref.reservation, ref.revision, ref.recipient))


@dataclass(frozen=True)
class Delivery:
    store: UUID
    event: UUID | Key
    limit: int
    attempts: int = 0
    status: str = "ready"
    lease_until: datetime | None = None

    def __post_init__(self):
        if (
            type(self.limit) is not int
            or self.limit < 1
            or type(self.attempts) is not int
            or self.attempts < 0
        ):
            raise ValueError("invalid dispatch budget")
        if self.status not in {
            "ready",
            "retry",
            "unknown",
            "quarantined",
            "sent",
            "in_flight",
            "early",
            "stale",
            "gap",
            "conflict",
            "blocked",
        }:
            raise ValueError("invalid delivery status")
        if (self.status == "in_flight") != (self.lease_until is not None):
            raise ValueError("invalid delivery lease")
        if self.lease_until is not None:
            if not isinstance(self.event, Key) or not self.attempts:
                raise ValueError("lease requires a scoped attempt")
            object.__setattr__(self, "lease_until", to_utc(self.lease_until))


class Outbox(Protocol):
    def load(self, store: UUID, event: UUID | Key) -> Delivery | None:
        """Return only committed rows."""
        ...

    def swap(
        self,
        before: Delivery | None,
        after: Delivery,
        actor: UUID | None,
        *,
        require_live: bool = False,
    ) -> bool:
        """Atomically compare the full row, persist and audit, then release the lock.

        None means insert only if absent. The monotonic attempt number identifies
        a lease within (store, key). For a response, require_live must also check
        the deadline at the write itself, even if acquiring the lock took time.
        """
        ...


class DeliveryRejected(Exception):
    """Confirmed permanent refusal by the recipient."""


class Consumer(Protocol):
    def applied(self, store: UUID, event: UUID | Key) -> bool | None:
        """False confirms non-delivery. None means the outcome is still unknown."""
        ...

    def apply_once(self, store: UUID, event: UUID | Key) -> None:
        """Atomically deduplicate by store and full key together with the effect.

        Raise ConnectionRefusedError only for confirmed transient non-delivery,
        DeliveryRejected for permanent refusal, and other OSError for uncertainty.
        """
        ...


@dataclass(frozen=True)
class Dispatcher:
    store: UUID
    queue: Outbox
    consumer: Consumer
    operators: frozenset[UUID] = frozenset()
    scope: Scope | None = None

    def send(self, event: UUID | Event | Reminder) -> str:
        return self._deliver(event, None)

    def retry(self, event: UUID | Event | Reminder, actor: UUID) -> str:
        if actor not in self.operators:
            raise PermissionError
        return self._deliver(event, actor)

    def recover(
        self, scan: Callable[[UUID, str, str], Iterable[Event | Reminder]]
    ) -> dict[Event | Reminder, str]:
        """Read a fresh committed batch, releasing the read before dispatch."""
        if not self.scope:
            raise ValueError("recovery requires a scope")
        batch = dict.fromkeys(scan(self.store, self.scope.consumer, self.scope.purpose))
        if any(ref.store != self.store for ref in batch):
            raise PermissionError
        ordered = sorted(batch, key=lambda ref: ref.version if isinstance(ref, Event) else 0)
        outcomes = {}
        for ref in ordered:
            try:
                outcomes[ref] = self.send(ref)
            except PermissionError:
                raise
            except OSError:
                outcomes[ref] = "unavailable"
        return outcomes

    def _load(self, event: UUID | Key) -> Delivery | None:
        job = self.queue.load(self.store, event)
        if job and (job.store, job.event) != (self.store, event):
            raise PermissionError
        return job

    def _expired(self, until: datetime) -> bool:
        if self.scope is None:
            raise ValueError("lease requires a scope")
        return to_utc(self.scope.clock()) >= until

    def _hold(self, ref: UUID | Event | Reminder) -> str | None:
        if isinstance(ref, UUID):
            return None
        scope = self.scope
        if scope is None:
            raise ValueError("scoped delivery required")
        if isinstance(ref, Reminder):
            if not scope.reminder or scope.reminder(self.store, scope.key(ref)) != ref:
                return "stale"
            return "early" if to_utc(scope.clock()) < ref.due else None

        if not scope.history:
            raise ValueError("committed history required")
        versions = {}
        seen = set()
        for row in scope.history(self.store, ref.aggregate):
            if (row.store, row.aggregate) != (self.store, ref.aggregate):
                raise PermissionError
            if versions.get(row.version) == row:
                continue
            if row.version in versions or row.event in seen:
                return "conflict"
            versions[row.version] = row
            seen.add(row.event)
        if any(version not in versions for version in range(1, ref.version + 1)):
            return "gap"
        if versions[ref.version] != ref:
            return "conflict"
        for version in range(1, ref.version):
            previous = self._load(scope.key(versions[version]))
            if previous is None:
                return "gap"
            if previous.status != "sent":
                return "blocked"
        return None

    def _finish(self, job: Delivery, status: str, *, response: bool = False) -> str:
        after = replace(job, status=status, lease_until=None)
        if response and job.lease_until:
            if self._expired(job.lease_until):
                return "expired"
            saved = self.queue.swap(job, after, None, require_live=True)
        else:
            saved = self.queue.swap(job, after, None)
        return status if saved else "changed"

    def _reconcile(self, job: Delivery) -> str | None:
        try:
            receipt = self.consumer.applied(self.store, job.event)
        except OSError:
            receipt = None
        if receipt is True:
            return self._finish(job, "sent")
        if receipt is not False:
            return self._finish(job, "quarantined")
        return None

    def _deliver(self, ref: UUID | Event | Reminder, actor: UUID | None) -> str:
        event: UUID | Key
        if self.scope:
            if not isinstance(ref, (Event, Reminder)) or ref.store != self.store:
                raise PermissionError
            event = self.scope.key(ref)
        elif isinstance(ref, UUID):
            event = ref
        else:
            raise ValueError("scoped delivery required")
        before = self._load(event)
        if before is None:
            if actor is not None or not self.scope or self.scope.limit is None:
                return "absent"
            job = Delivery(self.store, event, self.scope.limit)
        else:
            job = before
        if job.status in ("sent", "stale"):
            return job.status
        if job.lease_until and not self._expired(job.lease_until):
            return "busy"
        if actor is not None and job.status != "quarantined":
            return job.status
        if job.status == "quarantined" and actor is None:
            return job.status

        if job.status in ("in_flight", "unknown", "quarantined"):
            if result := self._reconcile(job):
                return result
        if reason := self._hold(ref):
            return reason
        if job.attempts >= job.limit and actor is None:
            return self._finish(job, "quarantined")
        until = to_utc(self.scope.clock()) + self.scope.lease if self.scope else None
        reserved = replace(
            job,
            attempts=job.attempts + 1,
            status="in_flight" if until else "unknown",
            lease_until=until,
        )
        if not self.queue.swap(before, reserved, actor):
            return "changed"
        # A reservation may have been edited while the claim was being committed.
        try:
            reason = self._hold(ref)
        except OSError:
            if until:
                self.queue.swap(reserved, job, None, require_live=True)
            raise
        if until and self._expired(until):
            return "expired"
        if reason:
            # No transport call yet. Release only our live claim without spending budget.
            held = replace(job, status="stale", lease_until=None) if reason == "stale" else job
            if not until:
                raise ValueError("a scoped hold requires a lease")
            if self.queue.swap(reserved, held, None, require_live=True):
                return reason
            return "changed"
        try:
            self.consumer.apply_once(self.store, event)
            status = "sent"
        except ConnectionRefusedError:
            status = "retry" if reserved.attempts < reserved.limit else "quarantined"
        except DeliveryRejected:
            status = "quarantined"
        except OSError:
            if not until:
                return "unknown"
            status = "unknown"
        return self._finish(reserved, status, response=True)
