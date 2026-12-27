"""Opt-in, store-scoped summaries. This consumer runs after the POS transaction commits."""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID, uuid4

from restaurant.access.public import Permission, Role
from restaurant.shared.clock import to_kst, to_utc
from restaurant.shared.idempotency import KeyReused
from restaurant.workflows.operating import Operations
from restaurant.workflows.operation_pressure import can_interrupt
from restaurant.workflows.trace_lifetime import TraceBook, _Receipt, _Summary

_MANUAL = ("open_worksheet", "enter_total", "enter_total", "back_to_ledger")


@dataclass(frozen=True)
class ManualClosing:
    store: UUID
    ref: UUID
    day: date
    steps: tuple[str, ...]
    success: bool
    manual: bool = True

    def valid(self, store):
        return (
            self.store == store
            and type(self.ref) is UUID
            and type(self.day) is date
            and type(self.success) is bool
            and self.manual is True
            and type(self.steps) is tuple
            and self.steps == _MANUAL
        )


@dataclass(frozen=True)
class Summary:
    days: int
    successes: int
    duplicates: int

    @property
    def rate(self):
        return self.successes / self.days if self.days else None

    @property
    def candidate(self):
        return self.successes >= 5 and self.successes * 5 >= self.days * 4


def summarize(rows):
    days = {}
    count = 0
    for day, success in rows:
        days[day] = days.get(day, False) or success
        count += 1
    return Summary(len(days), sum(days.values()), count - len(days))


@dataclass(frozen=True)
class Proposal:
    ref: UUID
    summary: Summary
    observed_at: tuple[datetime, ...]


def _decode_receipts(store, rows):
    receipts = {}
    for key, data, applied in rows:
        item = _Summary(*data)
        if (item.store, item.ref) != (store, key):
            raise PermissionError
        if (
            type(key) is not UUID
            or key in receipts
            or type(applied) is not bool
            or type(item.count) is not int
            or item.count < 0
            or type(item.deadline) is not datetime
            or item.deadline.utcoffset() is None
        ):
            raise ValueError("invalid observation receipt")
        receipts[key] = _Receipt(item, None, None, applied)
    return receipts


class _TracePort:
    """Adapt TraceBook's store transaction to the existing allowlisted tuple codec."""

    def __init__(self, tx):
        self.tx = tx
        self.store, self.actor, self.now = tx.store, tx.actor, to_utc(tx.now)
        self.audit = []
        self.cache = {}
        self.initial = {
            kind: tx.load(tx.store, kind, tx.store) or ()
            for kind in ("flow-days", "flow-shown", "flow-until")
        }
        self.manual = dict(self.initial["flow-days"])
        self.shown = dict(self.initial["flow-shown"])
        self.until = dict(self.initial["flow-until"])

    @contextmanager
    def transaction(self, store, actor, operation):
        self.tx.check(store, actor)
        yield self
        for _, _, name, outcome, _ in self.audit:
            self.tx.audit(name.removeprefix("sim."), outcome)
        self.audit.clear()

    def load(self, store, kind, ref):
        self.tx.check(store, self.actor)
        if kind == "trace-closing-until":
            return self.until.get(ref)
        if ref != store:
            raise PermissionError
        if kind not in self.cache:
            raw = self.tx.load(store, kind, ref)
            if kind in ("trace", "trace-backup"):
                raw = {key: _Summary(*data) for key, data in raw or ()}
            elif kind == "trace-receipts":
                raw = _decode_receipts(store, raw or ())
            elif kind == "trace-erased":
                raw = frozenset(raw or ())
            elif kind == "trace-retired":
                raw = dict(raw or ())
            self.cache[kind] = raw
        return self.cache[kind]

    def save(self, store, kind, ref, value):
        self.tx.check(store, self.actor)
        if kind == "trace-closing-until":
            self.until[ref] = value
            return
        if ref != store:
            raise PermissionError

        def fields(item):
            return item.store, item.ref, item.count, item.deadline

        encoded = value
        if kind in ("trace", "trace-backup"):
            encoded = tuple((key, fields(item)) for key, item in value.items())
        elif kind == "trace-receipts":
            encoded = tuple(
                (key, fields(item.summary), item.applied) for key, item in value.items()
            )
        elif kind == "trace-erased":
            encoded = tuple(sorted(value))
        elif kind == "trace-retired":
            encoded = tuple(value.items())
        self.tx.save(store, kind, ref, encoded)
        self.cache[kind] = value

    def evidence(self, visible):
        return {key: row for key, row in self.manual.items() if visible.get(key) == len(_MANUAL)}

    def flush(self):
        # The recovery image never carries the deletion ledger, approvals or feedback.
        revoked = self.load(self.store, "trace-withdrawn", self.store)
        live = self.load(self.store, "trace-receipts", self.store)
        self.manual = {key: row for key, row in self.manual.items() if key in live}
        self.shown = {
            actor: pair
            for actor, pair in self.shown.items()
            if not revoked and set(pair[1]).issubset(self.manual)
        }
        self.until = {
            actor: until for actor, until in self.until.items() if not revoked and until > self.now
        }
        for kind, rows in (
            ("flow-days", self.manual),
            ("flow-shown", self.shown),
            ("flow-until", self.until),
        ):
            data = tuple(rows.items())
            if data != self.initial[kind]:
                self.tx.save(self.store, kind, self.store, data)


@dataclass(frozen=True)
class Observations:
    operations: Operations
    capacity: int | None = None
    retention: timedelta | None = None
    allow: Callable | None = None
    verified_manual: Callable | None = None

    @contextmanager
    def _open(self, action):
        if (
            self.allow is None
            or type(self.capacity) is not int
            or self.capacity < 1
            or type(self.retention) is not timedelta
            or self.retention <= timedelta()
        ):
            raise PermissionError
        with self.operations._open(Permission.ORDER_READ) as (ctx, tx):
            if self.allow(ctx, action) is not True:
                raise PermissionError
            if action in ("proposal", "reject") and ctx.role is not Role.OWNER:
                raise PermissionError
            port = _TracePort(tx)
            yield ctx, TraceBook(port, self.capacity), port
            port.flush()

    def collect(self, ref, data, deadline):
        with self._open("collect") as (_, book, port):
            if type(ref) is not UUID or to_utc(deadline) > port.now + self.retention:
                return False
            if ref in port.manual:
                raise KeyReused
            return book.collect(ref, data, deadline)

    def manual(self, row: ManualClosing, deadline: datetime):
        with self._open("manual") as (ctx, book, port):
            if (
                type(row) is not ManualClosing
                or not row.valid(port.store)
                or row.day > to_kst(port.now).date()
                or to_utc(deadline) > port.now + self.retention
            ):
                return False
            if self.verified_manual is None or self.verified_manual(ctx, row) is not True:
                raise PermissionError
            identity = row.day, row.success
            prior = port.manual.get(row.ref)
            if prior is None and row.ref in port.load(port.store, "trace-receipts", port.store):
                raise KeyReused
            if prior and prior[:2] != identity:
                raise KeyReused
            if not book.collect(row.ref, {"count": len(row.steps)}, deadline):
                return False
            port.manual.setdefault(row.ref, (*identity, port.now))
            return True

    def results(self):
        with self._open("read") as (_, book, port):
            return {key: n for key, n in book.results().items() if key not in port.manual}

    def erase(self, ref):
        with self._open("erase") as (_, book, _):
            book.erase(ref)

    def withdraw(self):
        with self._open("withdraw") as (_, book, _):
            book.withdraw()

    def backup(self):
        with self._open("backup") as (_, book, _):
            book.backup()

    def recover(self):
        with self._open("recover") as (_, book, _):
            book.restore()
            return book.replay()

    def proposal(self, *, peak: bool):
        with self._open("proposal") as (ctx, book, port):
            visible = port.evidence(book.results())
            summary = summarize((day, success) for day, success, _ in visible.values())
            if peak is not False or not summary.candidate or book.closing_suppressed():
                return None
            prior = port.shown.get(port.actor)
            if prior and set(prior[1]) == visible.keys():
                return None
            if self.allow(ctx, "pressure") is not True:
                raise PermissionError
            if not can_interrupt(self.operations, ctx, port.tx):
                return None
            ref = uuid4()
            port.shown[port.actor] = ref, tuple(visible)
            port.tx.audit("flow.proposal", "shown")
            return Proposal(ref, summary, tuple(sorted(row[2] for row in visible.values())))

    def reject(self, ref: UUID):
        with self._open("reject") as (_, book, port):
            pair = port.shown.get(port.actor)
            visible = port.evidence(book.results())
            if not pair or pair[0] != ref or not set(pair[1]).issubset(visible):
                raise PermissionError
            book.closing_suppressed(reject=True)
            del port.shown[port.actor]
