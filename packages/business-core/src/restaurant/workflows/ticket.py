"""SIM-15 synthetic transitions. Seconds from last insertion rehearsal start, no network."""

from dataclasses import dataclass, replace
from uuid import UUID

from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key


@dataclass(frozen=True)
class Action:
    store: UUID
    order: UUID
    version: int
    name: str
    seconds: int = 0


@dataclass(frozen=True)
class Ticket:
    store: UUID
    order: UUID
    version: int
    state: str
    due: int | None = None
    actual: int | None = None
    attempts: int = 0
    notice: str = "idle"
    retry_at: int | None = None
    updated: int = 0
    requires_oven: bool = True


def _requires_oven(tx, action):
    # Legacy pizza-only fixtures have no line reader. Only a trusted zero skips insertion.
    read = getattr(tx, "pizza_count", None)
    if read is None:
        return True
    count = read(action.store, action.order)
    if type(count) is not int or count < 0:
        raise BusinessRejected("INVALID_PIZZA_COUNT")
    return count > 0


def _attempt(row, outcome, now):
    n = row.attempts + 1
    if n > 4:
        raise BusinessRejected("LIMIT")
    status = {"ok": "sent", "lost": "unknown", "failed": "retry" if n < 4 else "manual"}.get(
        outcome, "manual"
    )
    return replace(
        row, attempts=n, notice=status, retry_at=now + 2 ** (n - 1) if status == "retry" else None
    )


def _transition(current, action, tx):
    now, outcome = tx.now, tx.outcome
    name = action.name
    if current is None:
        if name == "accept" and action.version == 0:
            return Ticket(
                action.store,
                action.order,
                1,
                "waiting",
                updated=now,
                requires_oven=_requires_oven(tx, action),
            )
        raise BusinessRejected("MISSING")
    if current.version != action.version or now < current.updated:
        raise BusinessRejected("STALE")
    row = replace(current, version=current.version + 1, updated=now)
    if row.state == "waiting" and name in ("cancel", "start"):
        return replace(row, state="cancelled" if name == "cancel" else "cooking")
    if row.state == "cooking" and row.requires_oven and name == "insert":
        return replace(row, state="baking", due=now + 360)
    if name == "retry" and row.notice == "retry" and now >= row.retry_at:
        return _attempt(row, outcome, now)
    if row.notice == "unknown" and name in ("confirmed", "unavailable"):
        return replace(row, notice="sent" if name == "confirmed" else "manual")
    if row.state == "baking":
        if name == "extend" and row.notice == "idle" and now < row.due and action.seconds > 0:
            return replace(row, due=row.due + action.seconds)
        if name == "timer" and row.notice == "idle" and now >= row.due:
            return _attempt(row, outcome, now)
    if name == "staff" and (
        row.state == "baking" or (row.state == "cooking" and row.requires_oven is False)
    ):
        done = replace(row, state="done", actual=now)
        return _attempt(done, outcome, now) if row.notice == "idle" else done
    raise BusinessRejected("INVALID_TRANSITION")


@dataclass(frozen=True)
class Board:
    store: UUID
    actor: UUID
    repository: object

    def run(self, action: Action, *, key: str) -> Ticket:
        validate_key(key)
        if action.store != self.store:
            raise PermissionError
        if (
            type(action.version) is not int
            or type(action.seconds) is not int
            or not isinstance(action.order, UUID)
        ):
            raise BusinessRejected("INVALID_ACTION")
        scope = (self.store, self.actor, "sim.ticket", key)
        with self.repository.transaction() as tx:
            if tx.allowed(self.store, self.actor, action) is not True:
                raise PermissionError
            previous = tx.prior(scope)
            if previous is not None:
                original, result = previous
                if original != action:
                    raise KeyReused
                if result is not None:
                    if (result.store, result.order) != (self.store, action.order):
                        raise PermissionError
                    return result
            current = tx.load(self.store, action.order)
            if current and (current.store, current.order) != (self.store, action.order):
                raise PermissionError
            try:
                result = _transition(current, action, tx)
            except BusinessRejected as exc:
                failure = exc
                tx.record(scope, action, None)
            else:
                tx.record(scope, action, result)
                return result
        raise failure
