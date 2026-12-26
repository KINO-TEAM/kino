"""Synthetic L1 summaries. The deletion ledger is outside the recovery image."""

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from uuid import UUID

from restaurant.shared.clock import to_utc
from restaurant.shared.idempotency import KeyReused
from restaurant.workflows.ticket import Ticket


@dataclass(frozen=True)
class _Summary:
    store: UUID
    ref: UUID
    count: int
    deadline: datetime


@dataclass(frozen=True)
class _Receipt:
    summary: _Summary
    ticket: tuple[UUID, int] | None
    stage: str | None
    applied: bool = False


def _active_stage(ticket: Ticket) -> str | None:
    """Only retain the approved stage, never the ticket or free-form notice data."""
    if ticket.actual is not None or ticket.state not in ("waiting", "cooking", "baking"):
        return None
    if ticket.state == "baking" and ticket.notice == "sent":
        return "estimated_packing"
    return ticket.state if ticket.notice == "idle" else None


@dataclass
class _Ledger:
    rows: dict[UUID, _Summary]
    receipts: dict[UUID, _Receipt]
    erased: set[UUID]
    retired: dict[UUID, int]
    revoked: bool

    def erase(self, ref):
        self.erased.add(ref)
        self.rows.pop(ref, None)
        receipt = self.receipts.pop(ref, None)
        if receipt and receipt.ticket is not None:
            order, version = receipt.ticket
            self.retired[order] = max(version, self.retired.get(order, 0))

    def latest_versions(self):
        # A lost or erased newer observation must never select an older ticket again.
        versions = self.retired.copy()
        for receipt in self.receipts.values():
            if receipt.ticket is not None:
                order, version = receipt.ticket
                versions[order] = max(version, versions.get(order, 0))
        return versions

    def verify(self, store, source):
        for ref, item in source.items():
            if ref in self.erased:
                continue
            if type(item) is not _Summary or (item.store, item.ref) != (store, ref):
                raise PermissionError
            receipt = self.receipts.get(ref)
            if receipt is None or type(item.count) is not int or item != receipt.summary:
                raise KeyReused


def after_commit(result, enqueue):
    """Only call after the business transaction. Never retain diagnostic text."""
    try:
        enqueue()
    except Exception:
        pass
    return result


@dataclass(frozen=True)
class TraceBook:
    session: object
    capacity: int
    _scope: tuple[UUID, UUID] = field(init=False)

    def __post_init__(self):
        if type(self.capacity) is not int or self.capacity < 1:
            raise ValueError("capacity")
        object.__setattr__(self, "_scope", (self.session.store, self.session.actor))

    @contextmanager
    def _edit(self, operation):
        store, actor = self._scope
        if (self.session.store, self.session.actor) != self._scope:
            raise PermissionError
        with self.session.transaction(store, actor, "sim.trace." + operation) as tx:

            def get(kind):
                return tx.load(store, kind, store)

            # Admission and replay share one receipt, independent of the recovery image.
            state = _Ledger(
                dict(get("trace") or {}),
                dict(get("trace-receipts") or {}),
                set(get("trace-erased") or ()),
                dict(get("trace-retired") or {}),
                operation == "withdraw" or bool(get("trace-withdrawn")),
            )
            image = dict(get("trace-backup") or {})
            now = to_utc(tx.now)
            for ref, receipt in tuple(state.receipts.items()):
                if state.revoked or ref in state.erased or receipt.summary.deadline <= now:
                    state.erase(ref)
            if state.revoked:
                state.rows.clear()
                image.clear()
            # Erasure needs only the authorized store and ref, even if recovery is unsafe.
            if operation != "erase":
                state.verify(store, state.rows)
                if operation == "restore":
                    state.verify(store, image)
                    state.rows.update(image)
                for ref in state.rows.keys() & state.erased:
                    del state.rows[ref]
                if len(state.rows) > self.capacity:
                    raise ValueError("recovery exceeds capacity")
            yield state, tx, now
            if operation == "backup":
                image = dict(state.rows)
            for ref in image.keys() & state.erased:
                del image[ref]
            changes = {
                "trace": state.rows,
                "trace-backup": image,
                "trace-receipts": state.receipts,
                "trace-erased": frozenset(state.erased),
                "trace-retired": state.retired,
                "trace-withdrawn": state.revoked,
            }
            changed = False
            for kind, value in changes.items():
                prior = get(kind)
                if prior != value and (prior is not None or value):
                    tx.save(store, kind, store, value)
                    changed = True
            if changed:
                tx.audit.append((store, actor, "sim.trace." + operation, "updated", now))

    def collect(
        self, ref: UUID, data: dict, deadline: datetime, *, ticket: Ticket | None = None
    ) -> bool:
        if (
            type(ref) is not UUID
            or type(data) is not dict
            or set(data) != {"count"}
            or type(data["count"]) is not int
            or data["count"] < 0
        ):
            return False
        item = _Summary(self._scope[0], ref, data["count"], to_utc(deadline))
        with self._edit("collect") as (state, tx, now):
            if (
                state.revoked
                or ref in state.erased
                or not now < item.deadline <= now + timedelta(days=30)
            ):
                return False
            revision = None
            stage = None
            if ticket is not None:
                if (
                    type(ticket) is not Ticket
                    or ticket.store != item.store
                    or type(ticket.order) is not UUID
                    or type(ticket.version) is not int
                    or ticket.version < 1
                    or ticket.requires_oven is not (item.count > 0)
                    or ticket != tx.load(item.store, "ticket", ticket.order)
                ):
                    return False
                revision = (ticket.order, ticket.version)
                stage = _active_stage(ticket)
                if stage is None or ticket.version <= state.retired.get(ticket.order, 0):
                    return False
            receipt = _Receipt(item, revision, stage)
            if ref in state.receipts:
                if replace(state.receipts[ref], applied=False) != receipt:
                    raise KeyReused
            else:
                if revision is not None:
                    for prior in state.receipts.values():
                        if prior.ticket == revision:
                            if prior.summary.count != item.count or prior.stage != stage:
                                raise KeyReused
                            return False
                if len(state.receipts) >= self.capacity:
                    return False
                state.receipts[ref] = receipt
            state.rows[ref] = item
            return True

    def replay(self, *, unavailable=False):
        # No external I/O. A failed summary remains pending under its original key.
        with self._edit("replay") as (state, _, _):
            if unavailable:
                return 0
            pending = [ref for ref in state.rows if not state.receipts[ref].applied]
            for ref in pending:
                state.receipts[ref] = replace(state.receipts[ref], applied=True)
            return len(pending)

    def closing_suppressed(self, *, reject=False):
        """Keep only an expiry for this operator and store, across proposal IDs."""
        store, actor = self._scope
        with self._edit("closing") as (state, tx, now):
            kind = "trace-closing-until"
            until = tx.load(store, kind, actor)
            if state.revoked:
                return True
            if until and now < until:
                return True
            if reject:
                tx.save(store, kind, actor, now + timedelta(days=7))
                tx.audit.append((store, actor, "sim.trace.closing", "reject", now))
            return False

    def results(self):
        with self._edit("read") as (state, _, _):
            return {
                ref: item.count
                for ref, item in state.rows.items()
                if state.receipts[ref].applied and state.receipts[ref].ticket is None
            }

    def ticket_counts(self, orders, *, confirmed: bool):
        """Join only applied counts to the current saved tickets in one synthetic read."""
        if confirmed is not True:
            raise PermissionError
        store, _ = self._scope
        with self._edit("read") as (state, tx, now):
            if state.revoked:
                return now, None
            latest = state.latest_versions()
            approved = {
                r.ticket: (r.stage, state.rows[ref].count)
                for ref, r in state.receipts.items()
                if r.applied and r.ticket is not None and ref in state.rows
            }
            current = {}
            for source, order in dict.fromkeys(orders):
                if source != store:
                    raise PermissionError
                if type(order) is not UUID:
                    raise ValueError("order")
                ticket = tx.load(store, "ticket", order)
                if ticket is None:
                    return now, None
                if type(ticket) is not Ticket or (ticket.store, ticket.order) != (store, order):
                    raise PermissionError
                if type(ticket.version) is not int or ticket.version < latest.get(order, 1):
                    return now, None
                observation = approved.get((order, ticket.version))
                if observation is None:
                    if ticket.state == "cancelled" or (
                        ticket.state == "done" and ticket.actual is not None
                    ):
                        continue
                    return now, None
                stage, count = observation
                if _active_stage(ticket) != stage or ticket.requires_oven is not (count > 0):
                    return now, None
                current[store, order] = observation
            return now, current

    def erase(self, ref: UUID):
        if type(ref) is not UUID:
            raise ValueError("ref")
        with self._edit("erase") as (state, _, _):
            state.erase(ref)

    def withdraw(self):
        with self._edit("withdraw"):
            pass

    def backup(self):
        with self._edit("backup"):
            pass

    def restore(self):
        with self._edit("restore"):
            pass
