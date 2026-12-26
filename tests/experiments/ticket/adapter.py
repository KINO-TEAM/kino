"""Two pure paths. A mismatch aborts the transaction before any effect is persisted."""

from dataclasses import replace
from types import SimpleNamespace

from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows.ticket import Ticket, _transition
from statemachine import State, StateMachine
from statemachine.exceptions import TransitionNotAllowed


class Kitchen(StateMachine):
    missing = State(initial=True)
    waiting = State()
    cooking = State()
    baking = State()
    done = State(final=True)
    cancelled = State(final=True)

    accept = missing.to(waiting)
    start = waiting.to(cooking)
    cancel = waiting.to(cancelled)
    insert = cooking.to(baking, cond="pizza")
    staff = baking.to(done) | cooking.to(done, unless="pizza")
    extend = baking.to.itself(cond="can_extend")
    timer = baking.to.itself(cond="expired")

    def __init__(self, row, now, seconds):
        self.row, self.now, self.seconds = row, now, seconds
        super().__init__(start_value=row.state if row else "missing")

    def pizza(self):
        return self.row.requires_oven

    def can_extend(self):
        return self.row.notice == "idle" and self.now < self.row.due and self.seconds > 0

    def expired(self):
        return self.row.notice == "idle" and self.now >= self.row.due


def candidate(row, action, clock):
    name = action.name
    now = clock.now
    if row and (row.version != action.version or now < row.updated):
        raise BusinessRejected("STALE")
    # Completing kitchen work does not prevent later notification reconciliation.
    if name in ("retry", "confirmed", "unavailable"):
        if row is None:
            raise BusinessRejected("MISSING")
        if name == "retry":
            allowed = row.notice == "retry" and now >= row.retry_at
        else:
            allowed = row.notice == "unknown"
        if not allowed:
            raise BusinessRejected("INVALID_TRANSITION")
        state = row.state
    else:
        machine = Kitchen(row, now, action.seconds)
        try:
            machine.send(name)
        except TransitionNotAllowed as error:
            raise BusinessRejected("INVALID_TRANSITION" if row else "MISSING") from error
        state = machine.current_state_value
    if not row:
        if action.version:
            raise BusinessRejected("MISSING")
        count = clock.pizza_count(action.store, action.order)
        if type(count) is not int or count < 0:
            raise BusinessRejected("INVALID_PIZZA_COUNT")
        return Ticket(action.store, action.order, 1, state, updated=now, requires_oven=count > 0)
    after = replace(row, version=row.version + 1, state=state, updated=now)
    if name == "insert":
        return replace(after, due=now + 360)
    if name == "extend":
        return replace(after, due=row.due + action.seconds)
    if name == "staff":
        after = replace(after, actual=now)
    if name in ("timer", "retry") or (name == "staff" and row.notice == "idle"):
        n = row.attempts + 1
        if n > 4:
            raise BusinessRejected("LIMIT")
        if clock.outcome == "failed" and n < 4:
            return replace(after, attempts=n, notice="retry", retry_at=now + (1, 2, 4)[n - 1])
        status = {"ok": "sent", "lost": "unknown"}.get(clock.outcome, "manual")
        return replace(after, attempts=n, notice=status, retry_at=None)
    if name in ("confirmed", "unavailable"):
        return replace(after, notice="sent" if name == "confirmed" else "manual")
    return after


def compare(before, action, now, pizzas, outcome):
    clock = SimpleNamespace(now=now, outcome=outcome, pizza_count=lambda *_: pizzas)

    def evaluate(fn):
        try:
            return fn(before, action, clock)
        except BusinessRejected as error:
            return error.code

    expected = evaluate(_transition)
    actual = evaluate(candidate)
    assert actual == expected, (action.name, expected, actual)
    return expected
