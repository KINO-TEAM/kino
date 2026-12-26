"""SIM-31 append one movement per committed stock-relevant event."""

from dataclasses import dataclass, replace
from uuid import UUID

from restaurant.shared.idempotency import BusinessRejected


@dataclass(frozen=True)
class Event:
    store: UUID
    order: UUID
    event: UUID
    sequence: int
    kind: str
    revision: int = 1

    def __post_init__(self):
        if (
            any(type(v) is not UUID for v in (self.store, self.order, self.event))
            or type(self.sequence) is not int
            or self.sequence < 1
            or type(self.revision) is not int
            or self.revision < 1
            or self.kind not in ("accept", "start", "cancel")
        ):
            raise ValueError("invalid stock event")


@dataclass(frozen=True)
class Balance:
    opening: int
    reserved: int
    consumed: int

    @property
    def available(self):
        return self.opening - self.reserved - self.consumed


@dataclass(frozen=True)
class Movement:
    store: UUID
    command: Event
    state: str
    shortages: tuple


_TRANSITIONS = {
    (None, "accept"): ("reserved", 1, 0),
    ("reserved", "start"): ("consumed", -1, 1),
    ("reserved", "cancel"): ("released", -1, 0),
    ("consumed", "cancel"): ("waste_review", 0, 0),
}


def apply(tx, cmd: Event) -> Movement:
    store = cmd.store
    old = tx.load(store, "stock-event", cmd.event)
    if old:
        if old.store != store or old.command != cmd:
            raise BusinessRejected("CONFLICT")
        return old
    if tx.settings["committed"].get((store, cmd.event)) != cmd:
        raise BusinessRejected("UNCONFIRMED")
    plan = tx.load(store, "requirements", cmd.order)
    if plan is None:
        raise BusinessRejected("NO_RECIPE")
    if (plan.store, plan.selection.store, plan.selection.order) != (store, store, cmd.order):
        raise PermissionError
    if plan.selection.revision != cmd.revision:
        raise BusinessRejected("REVISION")
    last = tx.load(store, "stock-head", cmd.order)
    if last and (last.store, last.command.order) != (store, cmd.order):
        raise PermissionError
    if cmd.sequence != (last.command.sequence + 1 if last else 1):
        raise BusinessRejected("SEQUENCE")
    step = _TRANSITIONS.get((last.state if last else None, cmd.kind))
    if not step:
        raise BusinessRejected("TRANSITION")
    state, reserve, consume = step
    shortages = []
    for item in plan.ingredients:
        identity = (item.name, item.unit)
        updated = _adjust(tx, store, identity, reserve * item.quantity, consume * item.quantity)
        if updated.available < 0:
            shortages.append(replace(item, quantity=-updated.available))
    result = Movement(store, cmd, state, tuple(shortages))
    tx.save(store, "stock-event", cmd.event, result)
    tx.save(store, "stock-head", cmd.order, result)
    return result


def _adjust(tx, store, identity, reserve, consume=0, *, minimum=0):
    balance = tx.load(store, "balance", identity)
    if balance is None:
        opening = tx.settings["opening"].get((store, *identity))
        if type(opening) is not int or opening < 0:
            raise BusinessRejected("MISSING_STOCK")
        balance = Balance(opening, 0, 0)
    if balance.reserved < minimum or balance.reserved + reserve < 0:
        raise BusinessRejected("RESERVATION")
    updated = Balance(balance.opening, balance.reserved + reserve, balance.consumed + consume)
    tx.save(store, "balance", identity, updated)
    return updated


def rebalance(tx, store, order, previous, updated):
    last = tx.load(store, "stock-head", order)
    if last is None or last.state != "reserved":
        raise BusinessRejected("KITCHEN")
    if (last.store, last.command.store, last.command.order) != (store, store, order):
        raise PermissionError
    before = {(i.name, i.unit): i.quantity for i in previous}
    after = {(i.name, i.unit): i for i in updated}
    shortages = []
    for key in sorted(before.keys() | after.keys()):
        old = before.get(key, 0)
        item = after.get(key)
        delta = (item.quantity if item else 0) - old
        balance = _adjust(tx, store, key, delta, minimum=old)
        if item and delta > 0 and balance.available < 0:
            shortages.append(replace(item, quantity=min(delta, -balance.available)))
    return tuple(shortages)
