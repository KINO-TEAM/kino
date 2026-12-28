"""One registered owner read. No delivery claim, receipt creation or payment write."""

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text

from restaurant.access.public import Permission, Role
from restaurant.shared.idempotency import BusinessRejected, ResultUnavailable
from restaurant.workflows.operating import Operations
from restaurant.workflows.operation_push import Enrolment, Registration, ReservationPush
from restaurant.workflows.order_changes import read_collection
from restaurant.workflows.reservations import Schedule


@dataclass(frozen=True)
class ReminderAccess:
    # Trusted local host bindings only. The browser never supplies a push target.
    target: Callable
    allow: Callable


def _reminder(ops, ctx, tx, order, session, access):
    row = tx.load(tx.store, "booking", order)
    if row is None:
        return None
    if not isinstance(row, Schedule) or (row.store, row.ref) != (tx.store, order):
        raise PermissionError

    def result(state, received_at=None):
        return dict(version=row.version, state=state, received_at=received_at)

    if row.due is None:
        return result("cancelled")
    if not row.released:
        return result("waiting")
    if access is None:
        return result("unavailable")
    try:
        grant = access.target(ctx, session)
        if type(grant) is not Registration or grant.store != tx.store:
            return result("unavailable")
        actual = Enrolment.read(tx, grant.device)
        if (
            not actual
            or not actual.active
            or actual.registration != grant
            or row.due < actual.since
        ):
            return result("unavailable")
        # A missing delivery attempt is only queued if the active signal really exists.
        created = tx.db.scalar(
            text("""SELECT created_at FROM kino_ops.signals
            WHERE store_id=:store AND topic='booking.due' AND entity=:order
            AND version=:version AND NOT retired"""),
            dict(store=tx.store, order=order, version=row.version),
        )
        if created is None or created <= actual.watermark:
            return result("unavailable")
        status = ReservationPush(ops, allow=access.allow).status_in(
            ctx, tx, grant, order, row.version
        )
    except PermissionError:
        return result("unavailable")
    return result(status.state or "queued", status.received_at)


def _ready(tx, ticket):
    row = tx.db.execute(
        text("""
        SELECT a.state,a.attempts FROM kino_ops.signals s
        LEFT JOIN kino_ops.attempts a ON (a.store_id,a.signal_id)=(s.store_id,s.signal_id)
          AND a.consumer='external_ready'
        WHERE s.store_id=:store AND s.entity=:order AND s.version=:version
          AND s.topic='order.ready' AND NOT s.retired
    """),
        dict(store=tx.store, order=ticket.order, version=ticket.revision),
    ).one_or_none()
    if row is None:
        return dict(version=ticket.revision, state="none", attempts=0)
    return dict(version=ticket.revision, state=row.state or "queued", attempts=row.attempts or 0)


def _history(bill):
    effective = {entry.reference: entry for entry in bill.entries}
    rows = [event.command for event in bill.history] if bill.history else bill.entries
    return [
        dict(
            collected=item.collected,
            amount=item.amount.amount,
            method=item.method,
            corrected=item.correct,
            effective=effective.get(item.reference) == item,
        )
        for item in rows
    ]


def order_evidence(ops: Operations, order: UUID, session: UUID, access: ReminderAccess | None):
    with ops._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
        if ctx.role is not Role.OWNER:
            raise PermissionError
        try:
            current = ops._current(tx, order)
            if current is None:
                return None
            ledger = read_collection(ctx, tx, order)
        except BusinessRejected:
            raise ResultUnavailable from None
        sale = current.sale
        if (sale.bill.version, sale.order.total) != (ledger.version, ledger.total):
            raise ResultUnavailable
        return dict(
            store=tx.store,
            order=order,
            version=sale.order.version,
            order_day=ledger.order_day,
            total=ledger.total.amount,
            collection=ledger.status,
            collection_version=ledger.version,
            outstanding=ledger.outstanding,
            history=_history(sale.bill),
            ready=_ready(tx, current.ticket),
            reminder=_reminder(ops, ctx, tx, order, session, access),
        )
