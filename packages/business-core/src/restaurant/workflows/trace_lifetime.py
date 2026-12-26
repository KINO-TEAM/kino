"""Synthetic L1 summaries. The deletion ledger is outside the recovery image."""

from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from restaurant.shared.clock import to_utc
from restaurant.shared.idempotency import KeyReused


@dataclass(frozen=True)
class _Summary:
    count: int
    deadline: datetime
    applied: bool = False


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

    def __post_init__(self):
        if type(self.capacity) is not int or self.capacity < 1:
            raise ValueError("capacity")

    @contextmanager
    def _edit(self, operation):
        s = self.session
        with s.transaction(s.store, s.actor, "sim.trace." + operation) as tx:

            def get(kind):
                return tx.load(s.store, kind, s.store)

            old = get("trace") or {}
            image = get("trace-backup") or {}
            revoked = bool(get("trace-withdrawn"))
            erased = set(get("trace-erased") or ())
            applied = set(get("trace-applied") or ())
            now = to_utc(tx.now)
            # Backups never roll back a withdrawal, deletion, or completed replay.
            rows = {**image, **old} if operation == "restore" else dict(old)
            for ref, item in tuple(rows.items()):
                if revoked or ref in erased or item.deadline <= now:
                    erased.add(ref)
                    del rows[ref]
                elif ref in applied:
                    rows[ref] = replace(item, applied=True)
            if len(rows) > self.capacity:
                raise ValueError("recovery exceeds capacity")
            yield rows, erased, now, revoked
            if operation == "withdraw":
                revoked = True
                erased.update(rows)
                rows.clear()
            applied.update(ref for ref, item in rows.items() if item.applied)
            applied.difference_update(erased)
            if revoked:
                applied.clear()
            if operation == "backup":
                tx.save(s.store, "trace-backup", s.store, dict(rows))
            if (
                rows != old
                or erased != set(get("trace-erased") or ())
                or revoked != bool(get("trace-withdrawn"))
                or operation == "backup"
            ):
                tx.save(s.store, "trace-applied", s.store, frozenset(applied))
                tx.save(s.store, "trace", s.store, rows)
                tx.save(s.store, "trace-erased", s.store, frozenset(erased))
                tx.save(s.store, "trace-withdrawn", s.store, revoked)
                tx.audit.append((s.store, s.actor, "sim.trace." + operation, "updated", now))

    def collect(self, ref: UUID, data: dict, deadline: datetime) -> bool:
        if (
            type(ref) is not UUID
            or type(data) is not dict
            or set(data) != {"count"}
            or type(data["count"]) is not int
            or data["count"] < 0
        ):
            return False
        item = _Summary(data["count"], to_utc(deadline))
        with self._edit("collect") as (rows, erased, now, revoked):
            if revoked or ref in erased or item.deadline <= now:
                return False
            if ref in rows:
                if replace(rows[ref], applied=False) != item:
                    raise KeyReused
                return True
            if len(rows) >= self.capacity:
                return False
            rows[ref] = item
            return True

    def replay(self, *, unavailable=False):
        # No external I/O. A failed summary remains pending under its original key.
        with self._edit("replay") as (rows, _, _, _):
            if unavailable:
                return 0
            pending = [ref for ref, item in rows.items() if not item.applied]
            for ref in pending:
                rows[ref] = replace(rows[ref], applied=True)
            return len(pending)

    def results(self):
        with self._edit("read") as (rows, _, _, _):
            return {ref: item.count for ref, item in rows.items() if item.applied}

    def erase(self, ref: UUID):
        if type(ref) is not UUID:
            raise ValueError("ref")
        with self._edit("erase") as (rows, erased, _, _):
            erased.add(ref)
            rows.pop(ref, None)

    def withdraw(self):
        with self._edit("withdraw"):
            pass

    def backup(self):
        with self._edit("backup"):
            pass

    def restore(self):
        with self._edit("restore"):
            pass
