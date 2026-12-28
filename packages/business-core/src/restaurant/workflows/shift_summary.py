"""Owner POS read model. Recipe quantities are estimates, never physical measurements."""

from collections import Counter
from datetime import timedelta

from restaurant.access.public import Permission, Role
from restaurant.inventory.public import stock
from restaurant.orders.public import business_date_of
from restaurant.shared.clock import to_utc
from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows.device_sessions import Directory, Lease
from restaurant.workflows.operating import Operations
from restaurant.workflows.operation_closing import day_orders
from restaurant.workflows.operation_pressure import current_counts, pressure
from restaurant.workflows.order_changes import _manufactured, _pinned


def _position(ops, tx, order, day):
    current = ops._current(tx, order)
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


def _usage(ops, ctx, tx, day):
    totals = {"reserved": Counter(), "consumed": Counter()}
    missing = review = 0
    for order in day_orders(ctx, day):
        try:
            state, ingredients = _position(ops, tx, order, day)
        except BusinessRejected:
            missing += 1
            continue
        if state == "waste_review":
            review += 1
        for item in ingredients:
            totals[state][item.name, item.unit] += item.quantity
    rows = [
        dict(name=name, unit=unit, **{key: counts[name, unit] for key, counts in totals.items()})
        for name, unit in sorted(totals["reserved"].keys() | totals["consumed"].keys())
    ]
    return rows, missing, review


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
            usage, missing, review = _usage(ops, ctx, tx, day)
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
            missing=missing,
            review=review,
            usage=usage,
            load=load,
        )
