"""Synthetic cancellation before cooking. No refund or external synchronization."""

from dataclasses import dataclass, replace
from datetime import date
from uuid import UUID

from restaurant.access.public import (
    Permission,
    PermissionDeniedError,
    StoreContext,
    require_permission,
)
from restaurant.orders.collections import require_editable
from restaurant.orders.domain.snapshots import OrderSnapshot
from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key
from restaurant.shared.money import Money


@dataclass(frozen=True)
class CancelState:
    order: UUID
    version: int
    order_day: date
    snapshot: OrderSnapshot
    remaining: tuple[int, ...]


@dataclass(frozen=True)
class CancelPolicy:
    reasons: frozenset[str]
    basis: str


@dataclass(frozen=True)
class Cancel:
    store: UUID
    order: UUID
    version: int
    counts: tuple[int, ...]
    reason: str


@dataclass(frozen=True)
class Cancellation:
    actor: UUID
    request: Cancel
    after: CancelState
    day: date
    delta: int


def _cancel(ctx, tx, cmd, policy, today):
    state = tx.load(ctx.store_id, cmd.order)
    if state.order != cmd.order or state.snapshot.store_id != ctx.store_id:
        raise PermissionDeniedError
    if not policy or policy.basis not in ("order_day", "cancel_day") or state.snapshot.adjustments:
        raise BusinessRejected("HOLD")
    if not cmd.reason.strip() or cmd.reason not in policy.reasons:
        raise BusinessRejected("REASON")
    if state.version != cmd.version:
        raise BusinessRejected("VERSION_CONFLICT")
    lines = state.snapshot.items
    if len(lines) != len(cmd.counts) or len(lines) != len(state.remaining) or not any(cmd.counts):
        raise BusinessRejected("QUANTITY")
    delta = 0
    left = []
    for line, available, count in zip(lines, state.remaining, cmd.counts, strict=True):
        if type(available) is not int or not 0 <= count <= available <= line.quantity:
            raise BusinessRejected("QUANTITY")
        left.append(available - count)
        # Snapshot unit_price includes options under both sum and highest rules.
        delta -= line.unit_price.amount * count
    total = Money.total(line.unit_price * n for line, n in zip(lines, state.remaining, strict=True))
    require_editable(tx, cmd, total)
    after = replace(state, remaining=tuple(left), version=state.version + 1)
    return Cancellation(
        ctx.user.id, cmd, after, state.order_day if policy.basis == "order_day" else today, delta
    )


def cancel_order(
    ctx: StoreContext,
    repository,
    cmd: Cancel,
    *,
    key: str,
    policy: CancelPolicy | None,
    today: date,
) -> Cancellation:
    """The transaction serializes the order, kitchen state and request key."""
    require_permission(ctx.role, Permission.ORDER_CREATE)
    if cmd.store != ctx.store_id:
        raise PermissionDeniedError
    validate_key(key)
    if (
        type(cmd.version) is not int
        or cmd.version < 1
        or type(cmd.counts) is not tuple
        or any(type(n) is not int for n in cmd.counts)
        or not isinstance(cmd.reason, str)
    ):
        raise BusinessRejected("INVALID_CANCEL")
    scope = (ctx.store_id, ctx.user.id, "sim.cancel", key)
    with repository.transaction() as tx:
        prior = tx.prior(scope)
        if prior is not None:
            original, event = prior
            if original != cmd:
                raise KeyReused
            if event is not None:
                if (
                    event.actor != ctx.user.id
                    or event.request != cmd
                    or event.after.snapshot.store_id != ctx.store_id
                    or event.after.order != cmd.order
                ):
                    raise PermissionDeniedError
                return event
        if tx.authorized(ctx, cmd) is not True:
            raise BusinessRejected("APPROVAL")
        try:
            event = _cancel(ctx, tx, cmd, policy, today)
        except BusinessRejected as exc:
            failure = exc
            tx.record(scope, cmd, None)
        else:
            tx.record(scope, cmd, event)
            return event
    raise failure


def cancellation_totals(ctx: StoreContext, events) -> dict[date, int]:
    """One committed cancellation per store, order and base revision."""
    require_permission(ctx.role, Permission.ORDER_READ)
    totals = {}
    seen = {}
    for event in events:
        request = event.request
        if request.store != ctx.store_id:
            continue
        if (
            event.after.snapshot.store_id != ctx.store_id
            or type(event.day) is not date
            or request.order != event.after.order
            or type(request.version) is not int
            or request.version < 1
            or type(event.after.version) is not int
            or event.after.version != request.version + 1
            or type(request.counts) is not tuple
            or type(event.after.remaining) is not tuple
            or any(type(n) is not int for n in (*request.counts, *event.after.remaining))
            or type(event.delta) is not int
        ):
            raise BusinessRejected("CANCELLATION_CONFLICT")
        key = (request.store, request.order, request.version)
        if key in seen:
            if seen[key] != event:
                raise BusinessRejected("CANCELLATION_CONFLICT")
            continue
        seen[key] = event
        totals[event.day] = totals.get(event.day, 0) + event.delta
    return totals
