"""Owner-only POS closing. All authorizers consult trusted local evidence, never a PIN."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, time
from uuid import UUID

from restaurant.access.public import Permission, Role
from restaurant.orders.public import committed_order_ids
from restaurant.shared.clock import to_utc
from restaurant.shared.idempotency import ResultUnavailable
from restaurant.shared.money import Money
from restaurant.workflows.operating import Operations


def day_orders(ctx, day: date) -> Iterator[UUID]:
    anchor = None
    while True:
        page = committed_order_ids(ctx, day, anchor, 100)
        yield from page
        if len(page) < 100:
            return
        anchor = page[-1]


@dataclass(frozen=True)
class ClosingTarget:
    store: UUID
    actor: UUID
    session: UUID
    day: date
    cutoff: time


@dataclass(frozen=True)
class PinEvidence:
    target: ClosingTarget
    verified_at: datetime
    expires_at: datetime


def require_pin(role, target, evidence, now):
    if (
        role is not Role.OWNER
        or type(evidence) is not PinEvidence
        or evidence.target != target
        or type(evidence.verified_at) is not datetime
        or type(evidence.expires_at) is not datetime
        or evidence.verified_at.utcoffset() is None
        or evidence.expires_at.utcoffset() is None
        or not to_utc(evidence.verified_at) <= to_utc(now) < to_utc(evidence.expires_at)
    ):
        raise PermissionError


@dataclass(frozen=True)
class SourceTotal:
    """Already normalized by an approved, independent importer. No file contents or order keys."""

    reference: UUID
    store: UUID
    day: date
    cutoff: time
    format: str
    channel: str
    basis: str
    discounts: str
    cancellations: str
    total: Money

    def matches(self, target):
        return (
            type(self.reference) is UUID
            and (self.store, self.day, self.cutoff) == (target.store, target.day, target.cutoff)
            and self.format in ("csv", "xlsx")
            and self.channel == "pos"
            and self.basis == "order_total"
            and self.discounts == "no_discount"
            and self.cancellations == "no_cancellation"
            and type(self.total) is Money
        )


@dataclass(frozen=True)
class ClosingTotals:
    store: UUID
    day: date
    cutoff: time
    total: Money
    delta: int | None


@dataclass(frozen=True)
class ClosingDesk:
    operations: Operations
    session: UUID | None = None
    allow: Callable | None = None
    verified_pin: Callable | None = None
    verified_source: Callable | None = None

    def read(self, store: UUID, day: date, *, source: SourceTotal | None = None):
        ops = self.operations
        if (
            store != ops.store
            or type(day) is not date
            or type(self.session) is not UUID
            or self.allow is None
            or self.verified_pin is None
        ):
            raise PermissionError
        with ops._open(Permission.ORDER_READ) as (ctx, tx):
            target = ClosingTarget(tx.store, tx.actor, self.session, day, ctx.business_day_cutoff)
            if ctx.role is not Role.OWNER or self.allow(ctx, target) is not True:
                raise PermissionError
            require_pin(ctx.role, target, self.verified_pin(target), tx.now)
            if source is not None and (
                type(source) is not SourceTotal
                or not source.matches(target)
                or self.verified_source is None
                or self.verified_source(ctx, target, source) is not True
            ):
                raise PermissionError

            total = Money.won(0)
            for order in day_orders(ctx, day):
                current = ops._current(tx, order)
                if current is None:
                    raise ResultUnavailable
                sale = current.sale
                if sale.bill.order_day != day or sale.bill.total != sale.order.total:
                    raise ResultUnavailable
                # The current independent input has no revision or cancellation semantics.
                if source is not None and (sale.order.version != 1 or sale.order.cancelled):
                    raise ResultUnavailable
                total += sale.order.total
            delta = None if source is None else source.total.amount - total.amount
            tx.audit("closing.read", "pin_verified" if source is None else "totals_compared")
            return ClosingTotals(store, day, target.cutoff, total, delta)
