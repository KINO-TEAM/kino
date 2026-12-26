"""SIM-21 schedule rehearsal in the existing KST business calendar."""

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from uuid import UUID

from restaurant.shared.clock import to_kst, to_utc
from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows.rehearsal import execute


@dataclass(frozen=True)
class Booking:
    store: UUID
    ref: UUID
    version: int
    at: datetime
    minutes: int = 30
    cancel: bool = False

    def __post_init__(self):
        if (
            type(self.version) is not int
            or self.version < 0
            or type(self.minutes) is not int
            or self.minutes < 0
            or type(self.cancel) is not bool
        ):
            raise ValueError("invalid booking")
        object.__setattr__(self, "at", to_utc(self.at))


@dataclass(frozen=True)
class Schedule:
    store: UUID
    ref: UUID
    version: int
    at: datetime
    day: date
    due: datetime | None
    released: bool = False


def _load(tx, cmd):
    row = tx.load(cmd.store, "booking", cmd.ref)
    if row and (row.store, row.ref) != (cmd.store, cmd.ref):
        raise PermissionError
    return row


def _schedule(tx, cmd):
    row = _load(tx, cmd)
    if (
        cmd.version != (row.version if row else 0)
        or (not row and cmd.cancel)
        or (row and row.due is None)
    ):
        raise BusinessRejected("STALE")
    at = row.at if cmd.cancel else cmd.at
    local = to_kst(at)
    day = local.date() - timedelta(days=int(local.time() < tx.settings["cutoff"]))
    due = None if cmd.cancel else at - timedelta(minutes=cmd.minutes)
    result = Schedule(cmd.store, cmd.ref, cmd.version + 1, at, day, due)
    if row and row.released:
        tx.retire(row)
    tx.save(cmd.store, "booking", cmd.ref, result)
    return result


def book(session, command: Booking, key: str) -> Schedule:
    return execute(session, "sim.booking", command, key, _schedule)


def _release(tx, cmd):
    row = _load(tx, cmd)
    if row != cmd or row.released or row.due is None:
        raise BusinessRejected("STALE")
    if to_utc(tx.now) < row.due:
        raise BusinessRejected("EARLY")
    result = replace(row, released=True)
    tx.save(row.store, "booking", row.ref, result)
    tx.enqueue(result)
    return result


def release(session, scheduled: Schedule, key: str) -> Schedule:
    return execute(session, "sim.reminder", scheduled, key, _release)
