"""Owner POS read model. Recipe quantities are estimates, never physical measurements."""

from collections import Counter
from datetime import timedelta
from functools import cache

from restaurant.access.public import Permission, Role
from restaurant.inventory.public import stock
from restaurant.orders.public import business_date_of, placed_snapshot
from restaurant.shared.clock import to_utc
from restaurant.shared.idempotency import BusinessRejected, ResultUnavailable
from restaurant.workflows.device_sessions import Directory, Lease
from restaurant.workflows.operating import Operations
from restaurant.workflows.operation_closing import day_orders
from restaurant.workflows.operation_pressure import _stage, current_counts, pie_count, pressure
from restaurant.workflows.order_changes import _manufactured, _pinned


class _OrderRead:
    """Reuse evidence across stock and recipe checks for just this order under the read lock."""

    def __init__(self, tx):
        self.store = tx.store
        self.load = cache(tx.load)


def _position(tx, order, day, current):
    if current is None or current.sale.bill.order_day != day:
        raise BusinessRejected("REVISION")
    sale, ticket = current.sale, current.ticket
    if type(ticket.revision) is not int or ticket.revision < 1:
        raise BusinessRejected("REVISION")
    if ticket.state == "cancelled":
        # A full cancellation advances the sale but retains the original kitchen revision.
        head = tx.load(tx.store, "stock-head", order)
        if not isinstance(head, stock.Movement):
            raise BusinessRejected("REVISION")
        cmd = head.command
        if (head.store, cmd.store, cmd.order) != (tx.store, tx.store, order):
            raise PermissionError
        if (
            cmd.kind != "cancel"
            or cmd.revision != ticket.revision
            or head.state not in ("released", "waste_review")
            or stock.previous(tx, cmd) != head
        ):
            raise BusinessRejected("REVISION")
        if head.state == "waste_review" and ticket.actual is None:
            resolution = tx.load(tx.store, "stock-resolution", cmd.event)
            if resolution in ("used", "discarded", "reusable"):
                return "released", ()
        return head.state, ()

    if sale.order.cancelled is not False:
        raise BusinessRejected("REVISION")
    if ticket.revision != sale.order.version:
        # Approved financial corrections do not change what was cooked.
        sale = _manufactured(tx, sale, ticket)
    _pinned(tx, sale)
    stock.check_ticket(tx, ticket)
    plan = tx.load(tx.store, "requirements", order)
    return ("consumed" if ticket.state == "done" else "reserved"), plan.ingredients


def _check(ops, current, state, now):
    ticket = current.ticket
    number = current.sale.order.number
    if state == "waste_review":
        return dict(number=number, status=state, pies=None)
    if state == "reserved" and ticket.notice in ("queued", "sent"):
        if _stage(ticket, now) != "estimated_packing":
            raise BusinessRejected("KITCHEN")
        pies = pie_count(ops, current.sale, ticket)
        if not pies:
            raise BusinessRejected("KITCHEN")
        return dict(number=number, status=ticket.notice, pies=pies)
    return None


def _missing(ctx, order, day):
    # Even if the operational worker has not prepared a ticket, the POS has a number.
    try:
        number, accepted, _ = placed_snapshot(ctx, order)
    except ResultUnavailable:
        number = None
    else:
        if accepted != day:
            raise PermissionError
    return dict(number=number, status="missing", pies=None)


def _usage(ops, ctx, tx, day):
    totals = {"reserved": Counter(), "consumed": Counter()}
    checks = []
    for order in day_orders(ctx, day):
        try:
            evidence = _OrderRead(tx)
            current = ops._current(evidence, order)
            state, ingredients = _position(evidence, order, day, current)
            check = _check(ops, current, state, tx.now)
        except BusinessRejected:
            checks.append(_missing(ctx, order, day))
            continue
        if check:
            checks.append(check)
        for item in ingredients:
            totals[state][item.name, item.unit] += item.quantity
    rows = [
        dict(name=name, unit=unit, **{key: counts[name, unit] for key, counts in totals.items()})
        for name, unit in sorted(totals["reserved"].keys() | totals["consumed"].keys())
    ]
    return rows, checks


def _load(ops, ctx, tx, now):
    counts = current_counts(ops, ctx, tx)
    if counts is None:
        return None
    # One observation only. Do not update continuity or issue a suggestion.
    sample = pressure(now, timedelta(seconds=10), None, *counts)
    longest = sample.longest_wait
    return dict(
        waiting=sample.waiting,
        oven=sample.oven,
        packing=sample.estimated_packing,
        longest_seconds=None if longest is None else int(longest.total_seconds()),
        level=sample.level,
    )


def shift_summary(ops: Operations, directory: Directory, lease: Lease):
    if lease.use != "pos":
        raise PermissionError
    with ops._open(Permission.MENU_WRITE, read_only=True) as (ctx, tx):
        if ctx.role is not Role.OWNER:
            raise PermissionError
        directory.require_live(tx, lease)
        now = to_utc(tx.now)
        day = business_date_of(now, ctx.business_day_cutoff)
        try:
            usage, checks = _usage(ops, ctx, tx, day)
        except BusinessRejected:
            # A failed page cannot yield a complete order count or trigger a write audit.
            raise PermissionError from None
        load = _load(ops, ctx, tx, now)
        directory.require_live(tx, lease)
        return dict(
            store=str(tx.store),
            session=str(lease.session),
            day=day.isoformat(),
            observed_at=now.isoformat(),
            checks=checks,
            missing=sum(row["status"] == "missing" for row in checks),
            review=sum(row["status"] == "waste_review" for row in checks),
            usage=usage,
            load=load,
        )
