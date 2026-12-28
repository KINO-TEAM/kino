"""SIM-31 append one movement per committed stock-relevant event."""

from dataclasses import dataclass, replace
from uuid import UUID

from restaurant.kitchen.public import Ticket, current_ticket
from restaurant.shared.idempotency import BusinessRejected
from restaurant.shared.ids import new_id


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
            or self.kind not in ("accept", "start", "staff", "cancel")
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
    """Deficits observed after the movement, including earlier orders."""

    store: UUID
    command: Event
    state: str
    shortages: tuple
    actual: int | None = None
    waste: bool | None = None


@dataclass(frozen=True)
class ShortageNotice:
    """One incremental warning per store, order and reservation revision."""

    store: UUID
    order: UUID
    revision: int
    shortages: tuple


# After start a revision needs the exact kitchen ticket in the same transaction.
_TRANSITIONS = {
    (None, "accept"): ("reserved", 1, 0),
    ("accept", "start"): ("reserved", 0, 0),
    ("start", "staff"): ("consumed", -1, 1),
    ("accept", "cancel"): ("released", -1, 0),
    ("start", "cancel"): ("waste_review", 0, 0),
    ("staff", "cancel"): ("waste_review", 0, 0),
}


def current_plan(tx, store, order, revision, *, missing="REVISION"):
    plan = tx.load(store, "requirements", order)
    if plan is None:
        raise BusinessRejected(missing)
    if (plan.store, plan.selection.store, plan.selection.order) != (store, store, order):
        raise PermissionError
    if (
        plan.selection.revision != revision
        or tx.load(store, "requirements-history", (order, revision)) != plan
    ):
        raise BusinessRejected("REVISION")
    return plan


def _head(tx, plan):
    # Order edits advance the reservation without changing the accepted event.
    store, order = plan.store, plan.selection.order
    last = tx.load(store, "stock-head", order)
    applied = tx.load(store, "stock-plan", order)
    if last is None:
        if applied is not None or plan.selection.revision != 1:
            raise BusinessRejected("REVISION")
        return None
    if (last.store, last.command.store, last.command.order) != (store, store, order):
        raise PermissionError
    if (
        applied != (plan.selection, plan.ingredients)
        or tx.load(store, "stock-event", last.command.event) != last
        or (last.command.kind != "accept" and last.command.revision != plan.selection.revision)
    ):
        raise BusinessRejected("REVISION")
    return last


def previous(tx, cmd: Event) -> Movement | None:
    old = tx.load(cmd.store, "stock-event", cmd.event)
    if old is not None and (old.store != cmd.store or old.command != cmd):
        raise BusinessRejected("CONFLICT")
    return old


def _confirmed(tx, cmd):
    if tx.settings["committed"].get((cmd.store, cmd.event)) != cmd:
        raise BusinessRejected("UNCONFIRMED")


def apply(tx, cmd: Event) -> Movement:
    if cmd.kind == "staff" or (
        cmd.kind != "accept" and current_ticket(tx, cmd.store, cmd.order) is not None
    ):
        raise PermissionError
    old = previous(tx, cmd)
    if old is not None:
        return old
    _confirmed(tx, cmd)
    plan = current_plan(tx, cmd.store, cmd.order, cmd.revision, missing="NO_RECIPE")
    return _append(tx, cmd, plan, _head(tx, plan))


def _position(tx, before: Ticket):
    store, order, revision = before.store, before.order, before.revision
    plan = current_plan(tx, store, order, revision)
    last = _head(tx, plan)
    expected = {
        "waiting": ("accept", "reserved"),
        "cooking": ("start", "reserved"),
        "baking": ("start", "reserved"),
        "done": ("staff", "consumed"),
    }
    if (
        last is None
        or expected.get(before.state) != (last.command.kind, last.state)
        or before.actual != last.actual
        or (before.actual is not None) != (before.state == "done")
        or (
            before.actual is not None
            and (
                type(before.actual) is not int
                or type(last.actual) is not int
                or not 0 <= before.actual <= before.updated
            )
        )
    ):
        raise BusinessRejected("KITCHEN")
    return plan, last


def check_ticket(tx, ticket: Ticket) -> None:
    """Require the linked recipe and matching stock movement, even for a preview."""
    if current_ticket(tx, ticket.store, ticket.order) != ticket:
        raise BusinessRejected("KITCHEN")
    _position(tx, ticket)


def _successor(tx, before, after):
    store, order = before.store, before.order
    if (after.store, after.order) != (store, order) or current_ticket(tx, store, order) != after:
        raise PermissionError
    if after.revision != before.revision or after.version != before.version + 1:
        raise BusinessRejected("REVISION")
    return _position(tx, before)


def cancel_order(tx, before: Ticket, after: Ticket, *, waste: bool | None) -> Movement:
    """Apply an approved order cancellation in its own transaction's savepoint."""
    plan, last = _successor(tx, before, after)
    if after.state != "cancelled" or after.actual != before.actual:
        raise BusinessRejected("KITCHEN")
    if (before.state != "waiting" or waste is not None) and type(waste) is not bool:
        raise BusinessRejected("WASTE")
    cmd = Event(
        before.store,
        before.order,
        new_id(clock=lambda: tx.now),
        last.command.sequence + 1,
        "cancel",
        before.revision,
    )
    return _append(tx, cmd, plan, last, waste=waste)


def progress(tx, before: Ticket, after: Ticket, *, event: Event | None = None) -> Movement | None:
    """Check the old stock position against the ticket before using its saved successor."""
    store, order, revision = before.store, before.order, before.revision
    plan, last = _successor(tx, before, after)
    if event is not None:
        if (event.store, event.order, event.revision) != (store, order, revision):
            raise BusinessRejected("REVISION")
        if (event.kind, after.state) not in (("start", "cooking"), ("cancel", "cancelled")):
            raise BusinessRejected("KITCHEN")
        _confirmed(tx, event)
        return _append(tx, event, plan, last)

    if after.actual == before.actual:
        return None
    if (
        before.actual is not None
        or after.state != "done"
        or type(after.actual) is not int
        or after.actual != after.updated
    ):
        raise BusinessRejected("KITCHEN")
    cmd = Event(
        store, order, new_id(clock=lambda: tx.now), last.command.sequence + 1, "staff", revision
    )
    return _append(tx, cmd, plan, last, actual=after.actual)


def _append(tx, cmd, plan, last, *, actual=None, waste=None):
    store = cmd.store
    if previous(tx, cmd) is not None:
        raise BusinessRejected("CONFLICT")
    if cmd.sequence != (last.command.sequence + 1 if last else 1):
        raise BusinessRejected("SEQUENCE")
    step = _TRANSITIONS.get((last.command.kind if last else None, cmd.kind))
    if not step:
        raise BusinessRejected("TRANSITION")
    state, reserve, consume = step
    held = last is not None and last.state == "reserved"
    shortages, _ = _move(tx, plan, reserve, consume, held=held)
    result = Movement(store, cmd, state, shortages, actual, waste)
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
    if not reserve and not consume:
        return balance
    updated = replace(
        balance, reserved=balance.reserved + reserve, consumed=balance.consumed + consume
    )
    tx.save(store, "balance", identity, updated)
    return updated


def rebalance(tx, previous, updated, *, kitchen_ticket=None):
    before, after = previous.selection, updated.selection
    if (previous.store, before.order) != (updated.store, after.order):
        raise PermissionError
    if after.revision != before.revision + 1:
        raise BusinessRejected("REVISION")
    last = _head(tx, previous)
    if last is None or last.state != "reserved":
        raise BusinessRejected("KITCHEN")
    if kitchen_ticket is not None:
        if (
            last.command.kind != "start"
            or kitchen_ticket.state not in ("cooking", "baking")
            or (kitchen_ticket.store, kitchen_ticket.order, kitchen_ticket.revision)
            != (previous.store, before.order, before.revision)
            or kitchen_ticket.notice != "idle"
        ):
            raise BusinessRejected("KITCHEN")
        check_ticket(tx, kitchen_ticket)
    elif last.command.kind != "accept":
        raise BusinessRejected("KITCHEN")
    deficits, added = _move(tx, updated, reserve=1, consume=0, previous=previous.ingredients)
    if kitchen_ticket is not None:
        # A new manufacturing revision inherits cooking, never the old oven timer.
        event = Event(
            previous.store,
            before.order,
            new_id(clock=lambda: tx.now),
            last.command.sequence + 1,
            "start",
            after.revision,
        )
        if tx.load(previous.store, "stock-event", event.event) is not None:
            raise BusinessRejected("CONFLICT")
        movement = Movement(previous.store, event, "reserved", deficits)
        tx.save(previous.store, "stock-event", event.event, movement)
        tx.save(previous.store, "stock-head", before.order, movement)
    return added


def _move(tx, plan, reserve, consume, *, previous=(), held=False):
    """Apply an event or replace an existing reservation by its ingredient deltas."""
    store, selection = plan.store, plan.selection
    if selection.store != store:
        raise PermissionError
    before = {(i.name, i.unit): i.quantity for i in previous}
    after = {(i.name, i.unit): i for i in plan.ingredients}
    deficits, added = [], []
    for key in sorted(before.keys() | after.keys()):
        old = before.get(key, 0)
        item = after.get(key)
        quantity = item.quantity if item else 0
        delta = reserve * quantity - old
        balance = _adjust(
            tx, store, key, delta, consume * quantity, minimum=quantity if held else old
        )
        if item and balance.available < 0:
            deficits.append(replace(item, quantity=-balance.available))
            if delta > 0:
                added.append(replace(item, quantity=min(delta, -balance.available)))
    if reserve > 0:
        tx.save(store, "stock-plan", selection.order, (selection, plan.ingredients))
    if added:
        tx.enqueue(ShortageNotice(store, selection.order, selection.revision, tuple(added)))
    return tuple(deficits), tuple(added)


@dataclass(frozen=True)
class CountedBalance(Balance):
    """Physical adjustment and waste stay separate from cumulative recipe consumption."""

    offset: int
    wasted: int
    generation: int

    @property
    def available(self):
        return super().available + self.offset - self.wasted


def _tracked(balance):
    if isinstance(balance, CountedBalance):
        return balance
    return CountedBalance(balance.opening, balance.reserved, balance.consumed, 0, 0, 0)


def counted(balance, physical):
    if type(physical) is not int or physical < 0:
        raise BusinessRejected("INVALID_COUNT")
    before = _tracked(balance)
    difference = physical - (before.available + before.reserved)
    return replace(before, offset=before.offset + difference, generation=before.generation + 1)


def resolve_hold(tx, event, answer):
    cmd = event.command
    if (event.store, cmd.store) != (tx.store, tx.store):
        raise PermissionError
    plan = current_plan(tx, tx.store, cmd.order, cmd.revision)
    ticket = current_ticket(tx, tx.store, cmd.order)
    if (
        cmd.kind != "cancel"
        or event.state != "waste_review"
        or _head(tx, plan) != event
        or ticket is None
        or ticket.state != "cancelled"
        or ticket.actual is not None
        or ticket.revision != cmd.revision
        or answer not in ("used", "discarded", "reusable", "unknown")
        or tx.load(tx.store, "stock-resolution", cmd.event) is not None
    ):
        raise BusinessRejected("STALE_HOLD")
    if answer == "unknown":
        return
    for item in plan.ingredients:
        identity = item.name, item.unit
        current = tx.load(tx.store, "balance", identity)
        if not isinstance(current, Balance) or current.reserved < item.quantity:
            raise BusinessRejected("RESERVATION")
        base = _tracked(current)
        tx.save(
            tx.store,
            "balance",
            identity,
            replace(
                base,
                reserved=base.reserved - item.quantity,
                consumed=base.consumed + (item.quantity if answer == "used" else 0),
                wasted=base.wasted + (item.quantity if answer == "discarded" else 0),
                generation=base.generation + 1,
            ),
        )
    tx.save(tx.store, "stock-resolution", cmd.event, answer)
