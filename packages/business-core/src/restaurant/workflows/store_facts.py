"""Single-store read service shared by authorized transports. No model or network calls."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from restaurant.access.public import Permission, Role
from restaurant.inventory.public import stock
from restaurant.orders.public import business_date_of, latest_accepted_id
from restaurant.workflows import order_changes
from restaurant.workflows.operating import Operations
from restaurant.workflows.reservations import Schedule

DOMAINS = frozenset({"order", "kitchen", "collection", "inventory", "reservation", "notice"})


@dataclass(frozen=True)
class FactScope:
    session: UUID
    domains: frozenset[str]

    def check(self, domains):
        if (
            type(self.session) is not UUID
            or type(self.domains) is not frozenset
            or not domains
            or not domains <= self.domains <= DOMAINS
        ):
            raise PermissionError


def _typed(value, expected=int):
    # Persisted dataclass annotations alone cannot protect against malformed fields.
    if type(value) is not expected:
        raise ValueError("invalid evidence")
    return value


def _read(ctx, tx, current, domain):
    ticket = current.ticket
    sale = current.sale.order
    order = sale.order
    if domain == "order":
        return dict(
            number=_typed(sale.number),
            cancelled=_typed(sale.cancelled, bool),
            total=_typed(sale.total.amount),
            items=[]
            if sale.cancelled
            else [
                dict(item_id=_typed(i.menu_item_id, UUID), quantity=_typed(i.quantity))
                for i in sale.snapshot.items
            ],
        )
    if domain == "collection":
        bill = order_changes.read_collection(ctx, tx, order)
        if bill.status not in {"app_prepaid", "unpaid", "partial", "confirmed"}:
            return None
        return dict(
            version=_typed(bill.version), status=bill.status, outstanding=_typed(bill.outstanding)
        )
    if domain == "inventory":
        movement = tx.load(tx.store, "stock-head", order)
        if movement is None:
            return None
        if not isinstance(movement, stock.Movement) or (
            movement.store,
            movement.command.store,
            movement.command.order,
        ) != (tx.store, tx.store, order):
            raise PermissionError
        if (
            movement.state not in {"reserved", "consumed", "released", "waste_review"}
            or movement.command.revision != sale.version
        ):
            return None
        return dict(state=movement.state, sequence=_typed(movement.command.sequence))
    if domain == "reservation":
        row = tx.load(tx.store, "booking", order)
        if row is None:
            return None
        if not isinstance(row, Schedule) or (row.store, row.ref) != (tx.store, order):
            raise PermissionError
        return dict(
            at=_typed(row.at, datetime), version=_typed(row.version), cancelled=row.due is None
        )
    if ticket.revision != sale.version and not (
        ticket.revision is None and ticket.state == "waiting"
    ):
        return None
    if domain == "kitchen" and ticket.state in {
        "waiting",
        "cooking",
        "baking",
        "done",
        "cancelled",
    }:
        return dict(
            state=ticket.state,
            version=_typed(ticket.version),
            staff_confirmed=False if ticket.actual is None else _typed(ticket.actual) >= 0,
            due_epoch=None if ticket.due is None else _typed(ticket.due),
        )
    if domain == "notice" and ticket.notice in {
        "idle",
        "queued",
        "retry",
        "sent",
        "unknown",
        "manual",
    }:
        # Only the ticket's local intent. A queued message is never proof of delivery.
        return dict(ticket_state=ticket.notice, version=_typed(ticket.version))
    return None


def read_facts(
    ops: Operations, scope: FactScope, domains: frozenset[str], target: tuple[UUID, int] | None
):
    """Pin the current business day’s latest accepted order. No fallback on lag."""
    scope.check(domains)
    with ops._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
        if domains & {"inventory", "collection"} and ctx.role != Role.OWNER:
            raise PermissionError
        if target is None:
            day = business_date_of(tx.now, ctx.business_day_cutoff)
            order = latest_accepted_id(ctx, day)
            if order is None:
                return dict(outcome="clarify")
        else:
            order, revision = target
        current = ops._current(tx, order)
        if current is None:
            if target is None:
                return dict(outcome="unavailable")
            raise PermissionError
        version = _typed(current.sale.order.version)
        if target is None:
            return dict(outcome="ok", order_id=order, order_revision=version)
        if version != revision:
            return dict(outcome="stale")
        facts = {name: _read(ctx, tx, current, name) for name in sorted(domains)}
        return dict(
            outcome="partial" if None in facts.values() else "ok",
            order_id=order,
            order_revision=version,
            as_of=tx.now,
            facts=facts,
        )
