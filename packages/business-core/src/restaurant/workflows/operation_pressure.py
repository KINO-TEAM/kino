"""Read the operational kitchen, never an operator-supplied list or diagnostic sample."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import text

from restaurant.access.public import Permission
from restaurant.kitchen.public import Ticket
from restaurant.shared.clock import to_kst, to_utc
from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows.operating import Operations
from restaurant.workflows.operation_closing import day_orders
from restaurant.workflows.operation_codec import loads
from restaurant.workflows.trace_lifetime import _active_stage

PRESSURE_REFRESH = timedelta(seconds=5)
PRESSURE_MAX_GAP = PRESSURE_REFRESH * 2


@dataclass(frozen=True)
class Load:
    observed_at: datetime
    valid_until: datetime
    waiting: int
    oven: int
    estimated_packing: int
    longest_wait: timedelta | None
    level: str
    busy_for: timedelta

    @property
    def continuity(self):
        return self.observed_at, self.observed_at - self.busy_for if self.level == "busy" else None

    def suggest(self, at, *, enabled=False, rejected=None):
        if enabled is not True or rejected is not False or self.level != "busy":
            return None
        if not self.observed_at <= to_utc(at) < self.valid_until:
            return None
        return "consider_pause" if self.busy_for >= timedelta(minutes=10) else "extend"


def _level(waiting, oven, packing):
    count = waiting + oven + packing
    return "light" if count < 3 else "normal" if count < 6 else "busy"


def pressure(now, gap, prior, waiting, oven, packing, longest):
    last, start = prior or (None, None)
    if last is not None and (last > now or (start is not None and start > last)):
        return None
    level = _level(waiting, oven, packing)
    elapsed = timedelta()
    if level == "busy" and start is not None and now - last < gap:
        elapsed = now - start
    return Load(now, now + gap, waiting, oven, packing, longest, level, elapsed)


def _stage(ticket, now):
    # Operations queues delivery at timer expiry. Queued is never proof of delivery.
    if ticket.state == "baking" and ticket.actual is None:
        if type(ticket.due) is not int:
            return None
        if ticket.notice in ("queued", "sent"):
            return "estimated_packing" if now.timestamp() >= ticket.due else None
        if now.timestamp() >= ticket.due:
            return None
    return _active_stage(ticket)


def pie_count(ops, sale, ticket):
    pies = 0
    for line in sale.order.snapshot.items:
        pizza = ops.rules.pizza.get(line.menu_item_id)
        if type(pizza) is not bool:
            return None
        if pizza:
            pies += line.quantity
    if ticket.requires_oven is not (pies > 0):
        return None
    return pies


def _counts(ops, ctx, tx, now):
    local = to_kst(now)
    day = local.date() - timedelta(days=int(local.time() < ctx.business_day_cutoff))
    missing = set(day_orders(ctx, day))
    # Include unfinished tickets from previous days. A signal alone cannot prove a ticket.
    tickets = tx.db.execute(
        text("""SELECT ref, value FROM kino_ops.entries
                WHERE store_id=:store AND kind='ticket'"""),
        dict(store=tx.store),
    )
    waiting = oven = packing = 0
    longest = None
    for ref, value in tickets:
        order, ticket = loads(ref, tx.store), loads(value, tx.store)
        if type(ticket) is not Ticket or ticket.order != order:
            raise PermissionError
        missing.discard(order)
        if ticket.state == "cancelled" or (ticket.state == "done" and type(ticket.actual) is int):
            continue
        current = ops._current(tx, order)
        if current is None or ticket != current.ticket:
            return None
        sale = current.sale
        if sale.bill.order_day > day:
            return None
        accepted = tx.db.scalar(
            text("""SELECT created_at FROM kino_ops.signals
                    WHERE store_id=:store AND topic='kitchen.changed'
                    AND entity=:order AND version=1"""),
            dict(store=tx.store, order=order),
        )
        stage = _stage(ticket, now)
        if (
            stage is None
            or sale.order.cancelled
            or type(ticket.revision) is not int
            or type(ticket.version) is not int
            or ticket.revision < 1
            or ticket.revision != sale.order.version
            or ticket.revision != sale.selection.revision
            or ticket.version < ticket.revision
            or (ticket.state == "waiting" and ticket.version != ticket.revision)
            or ticket.updated > now.timestamp()
            or accepted is None
            or accepted > now
        ):
            return None
        pies = pie_count(ops, sale, ticket)
        if pies is None:
            return None
        if not pies:
            continue
        if stage == "estimated_packing":
            packing += pies
        elif stage == "baking":
            oven += pies
        else:
            waiting += pies
        wait = now - accepted
        longest = wait if longest is None else max(longest, wait)
    return None if missing else (waiting, oven, packing, longest)


def current_counts(ops, ctx, tx):
    try:
        return _counts(ops, ctx, tx, to_utc(tx.now))
    except BusinessRejected:
        return None


def preparation_estimate(items, menu_minutes, counts):
    """Use the longest parallel menu lead once, then apply Q15 to the entire order."""
    if not items or counts is None:
        return None
    minutes = [menu_minutes.get(line.menu_item_id) for line in items]
    if any(type(n) is not int or not 1 <= n <= 10080 for n in minutes):
        return None
    waiting, oven, packing, _ = counts
    if any(type(n) is not int or n < 0 for n in (waiting, oven, packing)):
        return None
    pies = waiting + oven + packing
    extra = 0 if pies < 6 else 5 if pies < 9 else 10 if pies < 12 else 15
    return dict(base_minutes=max(minutes), unfinished_pies=pies, extra_minutes=extra)


def can_interrupt(ops, ctx, tx):
    counts = current_counts(ops, ctx, tx)
    return counts is not None and _level(*counts[:3]) != "busy"


@dataclass(frozen=True)
class KitchenMonitor:
    operations: Operations
    max_gap: timedelta = PRESSURE_MAX_GAP
    allow: Callable | None = None

    def sample(self):
        gap = self.max_gap
        if (
            self.allow is None
            or type(gap) is not timedelta
            or not timedelta() < gap < timedelta(minutes=10)
        ):
            raise PermissionError
        gap = min(gap, PRESSURE_MAX_GAP)
        with self.operations._open(Permission.ORDER_READ) as (ctx, tx):
            if self.allow(ctx) is not True:
                raise PermissionError
            now = to_utc(tx.now)
            prior = tx.load(tx.store, "pressure", tx.store)
            counts = current_counts(self.operations, ctx, tx)
            sample = pressure(now, gap, prior, *counts) if counts is not None else None
            state = sample.continuity if sample else None
            if state != prior:
                tx.save(tx.store, "pressure", tx.store, state)
                tx.audit("pressure.sample", sample.level if sample else "unknown")
            return sample
