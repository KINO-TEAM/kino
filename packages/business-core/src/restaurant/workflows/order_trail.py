"""Read a complete revision chain under the store lock. Never replay a command."""

from dataclasses import replace
from datetime import datetime
from uuid import UUID

from restaurant.access.public import Permission, Role
from restaurant.inventory.public import Selection
from restaurant.kitchen.public import Ticket
from restaurant.orders.public import (
    Cancel,
    Cancellation,
    CancelState,
    Edit,
    EditPreview,
    cancellation_counts,
)
from restaurant.shared.idempotency import BusinessRejected, ResultUnavailable
from restaurant.workflows.operating import Operations
from restaurant.workflows.order_changes import ChangeAudit, OwnerPinTarget, _locked, _partial


def _edit(target, after):
    cmd, before, preview = target.command, target.before, target.preview
    if (
        not isinstance(preview, EditPreview)
        or preview.before != before
        or preview.after != after.snapshot
        or after.cancelled
        or target.ticket.state not in ("waiting", "cooking", "baking", "done")
        or (target.ticket.state in ("cooking", "baking") and target.ticket.notice != "idle")
        or (target.ticket.state == "done" and cmd.add)
        or (cmd.confirmed is not None and cmd.confirmed != after.total.amount)
        or (cmd.confirmed is None and before.total != after.total)
        or len(cmd.keep) != len(before.snapshot.items)
        or len(cmd.add) != len(preview.catalog_versions)
    ):
        raise ResultUnavailable
    kept = []
    for line, n in zip(before.snapshot.items, cmd.keep, strict=True):
        if type(n) is not int or not 0 <= n <= line.quantity:
            raise ResultUnavailable
        if n:
            kept.append(replace(line, quantity=n))
    lines = after.snapshot.items
    if tuple(kept) != lines[: len(kept)] or len(lines) != len(kept) + len(cmd.add):
        raise ResultUnavailable
    for added, line in zip(cmd.add, lines[len(kept) :], strict=True):
        if (added.item, added.quantity) != (line.menu_item_id, line.quantity) or sorted(
            added.options
        ) != sorted((o.option_id, o.quantity) for o in line.options):
            raise ResultUnavailable


def _cancel(ctx, audit, day):
    target, event = audit.target, audit.cancellation
    cmd, before, after = target.command, target.before, audit.after
    if (
        not isinstance(event, Cancellation)
        or target.preview is not None
        or event.request != cmd
        or event.actor != target.actor
        or event.completed_at != target.ticket.actual
        or not isinstance(event.after, CancelState)
        or event.after.order_day != day
        or event.after.snapshot != before.snapshot
        or not cancellation_counts(ctx, [event])
        or (cmd.waste is None) != (target.ticket.state == "waiting")
        or before.total.amount + event.delta != after.total.amount
    ):
        raise ResultUnavailable
    remaining = tuple(
        line.quantity - count for line, count in zip(before.snapshot.items, cmd.counts, strict=True)
    )
    if event.after.remaining != remaining:
        raise ResultUnavailable
    if any(remaining):
        if target.ticket.state != "waiting" or _partial(before, event) != after:
            raise ResultUnavailable
        return "partial_cancel"
    if replace(before, version=before.version + 1, cancelled=True) != after:
        raise ResultUnavailable
    return "cancel"


def _entry(ctx, sale, audit, after):
    if not isinstance(audit, ChangeAudit) or not isinstance(audit.target, OwnerPinTarget):
        raise ResultUnavailable
    target = audit.target
    cmd, ticket, before = target.command, target.ticket, sale.order
    if (
        type(audit.at) is not datetime
        or audit.at.utcoffset() is None
        or type(target.actor) is not UUID
        or target.before != before
        or audit.after != after
        or before.cancelled
        or before.number != after.number
        or type(cmd) not in (Edit, Cancel)
        or type(cmd.version) is not int
        or (cmd.store, cmd.order, cmd.version) != (ctx.store_id, before.order, before.version)
        or type(ticket) is not Ticket
        or (ticket.store, ticket.order) != (ctx.store_id, before.order)
        or ticket.state not in ("waiting", "cooking", "baking", "done")
        or type(ticket.revision) is not int
        or not 1 <= ticket.revision <= before.version
        or not isinstance(sale.selection, Selection)
        or (sale.selection.store, sale.selection.order) != (ctx.store_id, before.order)
        or ticket.revision != sale.selection.revision
        or type(ticket.version) is not int
        or ticket.version < ticket.revision
        or (ticket.state == "waiting" and ticket.version != ticket.revision)
        or type(ticket.updated) is not int
        or (ticket.state != "done" and ticket.revision != before.version)
        or (ticket.state == "done") != (ticket.actual is not None)
        or (
            ticket.actual is not None
            and (type(ticket.actual) is not int or not 0 <= ticket.actual <= ticket.updated)
        )
    ):
        raise ResultUnavailable
    if isinstance(cmd, Edit):
        if audit.cancellation is not None:
            raise ResultUnavailable
        _edit(target, after)
        action, waste = "edit", None
    else:
        action, waste = _cancel(ctx, audit, sale.bill.order_day), cmd.waste
    return dict(
        version=after.version,
        at=audit.at,
        action=action,
        before_total=before.total.amount,
        after_total=after.total.amount,
        before_quantity=sum(item.quantity for item in before.snapshot.items),
        after_quantity=0
        if after.cancelled
        else sum(item.quantity for item in after.snapshot.items),
        staff_done=ticket.actual is not None,
        waste=waste,
    )


def order_trail(ops: Operations, order: UUID):
    with ops._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
        if ctx.role is not Role.OWNER:
            raise PermissionError
        try:
            current = ops._current(tx, order)
            if current is None:
                return None
            with _locked(ctx, tx).transaction() as ledger:
                latest = ledger._sale(tx.store, order)
                after = latest.order
                if (
                    after.cancelled != (current.ticket.state == "cancelled")
                    or (after.cancelled and after.version == 1)
                    or not isinstance(latest.selection, Selection)
                    or (latest.selection.store, latest.selection.order) != (tx.store, order)
                    or latest.selection.revision != current.ticket.revision
                ):
                    raise ResultUnavailable
                rows = []
                for version in range(after.version - 1, 0, -1):
                    prior = ledger._sale(tx.store, order, version=version)
                    if prior.bill.order_day != latest.bill.order_day:
                        raise ResultUnavailable
                    audit = tx.load(tx.store, "order-change", (order, version))
                    rows.append(_entry(ctx, prior, audit, after))
                    after = prior.order
                rows.reverse()
                return dict(store=tx.store, order=order, version=latest.order.version, items=rows)
        except BusinessRejected:
            # A missing link invalidates the entire read and must not write a rejection receipt.
            raise ResultUnavailable from None
