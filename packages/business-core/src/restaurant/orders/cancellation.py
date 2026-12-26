"""Synthetic cancellation with locked kitchen evidence. No refund or external sync."""

from dataclasses import dataclass, replace
from datetime import date
from uuid import UUID

from restaurant.access.public import (
    Permission,
    PermissionDeniedError,
    StoreContext,
    require_permission,
)
from restaurant.orders.collections import canonical_change, change_evidence, require_unpaid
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
    reason: str | None = None
    waste: bool | None = None


@dataclass(frozen=True)
class Cancellation:
    actor: UUID
    request: Cancel
    after: CancelState
    day: date
    delta: int
    completed_at: int | None = None


def _delta(lines, counts):
    # The stored unit price already includes options under both pricing rules.
    return -sum(line.unit_price.amount * n for line, n in zip(lines, counts, strict=True))


def _cancel(ctx, tx, cmd, policy, today):
    state = tx.load(ctx.store_id, cmd.order)
    if state.order != cmd.order or state.snapshot.store_id != ctx.store_id:
        raise PermissionDeniedError
    if not policy or policy.basis not in ("order_day", "cancel_day") or state.snapshot.adjustments:
        raise BusinessRejected("HOLD")
    if type(state.version) is not int or state.version != cmd.version:
        raise BusinessRejected("VERSION_CONFLICT")
    evidence = change_evidence(tx, cmd)
    if evidence.actual is None:
        if not cmd.reason or not cmd.reason.strip() or cmd.reason not in policy.reasons:
            raise BusinessRejected("REASON")
    elif cmd.reason is not None:
        raise BusinessRejected("KITCHEN")
    lines = state.snapshot.items
    if len(lines) != len(cmd.counts) or len(lines) != len(state.remaining) or not any(cmd.counts):
        raise BusinessRejected("QUANTITY")
    left = []
    for line, available, count in zip(lines, state.remaining, cmd.counts, strict=True):
        if type(available) is not int or not 0 <= count <= available <= line.quantity:
            raise BusinessRejected("QUANTITY")
        left.append(available - count)
    total = Money.total(line.unit_price * n for line, n in zip(lines, state.remaining, strict=True))
    if evidence.state != "waiting":
        if any(left):
            raise BusinessRejected("KITCHEN")
        if cmd.waste is None:
            raise BusinessRejected("WASTE")
    require_unpaid(tx, cmd, total)
    after = replace(state, remaining=tuple(left), version=state.version + 1)
    return Cancellation(
        ctx.user.id,
        cmd,
        after,
        state.order_day if policy.basis == "order_day" else today,
        _delta(lines, cmd.counts),
        evidence.actual,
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
        or type(cmd.order) is not UUID
        or type(cmd.counts) is not tuple
        or any(type(n) is not int for n in cmd.counts)
        or (cmd.reason is not None and type(cmd.reason) is not str)
        or (cmd.waste is not None and type(cmd.waste) is not bool)
    ):
        raise BusinessRejected("INVALID_CANCEL")
    scope = (ctx.store_id, ctx.user.id, "sim.cancel", key)
    with repository.transaction() as tx:
        prior = tx.prior(scope)
        cmd = canonical_change(tx, cmd, prior)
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
                _validate_cancellation(event)
                return event
        try:
            if tx.authorized(ctx, cmd) is not True:
                raise BusinessRejected("APPROVAL")
            event = _cancel(ctx, tx, cmd, policy, today)
        except BusinessRejected as exc:
            failure = exc
            tx.record(scope, cmd, None)
        else:
            tx.record(scope, cmd, event)
            return event
    raise failure


def _validate_cancellation(event: Cancellation) -> None:
    request, after = event.request, event.after
    if event.completed_at is None:
        if not isinstance(request.reason, str) or not request.reason.strip():
            raise BusinessRejected("CANCELLATION_CONFLICT")
    elif (
        type(event.completed_at) is not int
        or event.completed_at < 0
        or request.reason is not None
        or type(request.waste) is not bool
        or type(after.remaining) is not tuple
        or any(after.remaining)
    ):
        raise BusinessRejected("CANCELLATION_CONFLICT")
    if (
        after.snapshot.store_id != request.store
        or type(event.day) is not date
        or request.order != after.order
        or type(request.version) is not int
        or request.version < 1
        or type(after.version) is not int
        or after.version != request.version + 1
        or (request.waste is not None and type(request.waste) is not bool)
        or type(request.counts) is not tuple
        or type(after.remaining) is not tuple
        or not len(request.counts) == len(after.remaining) == len(after.snapshot.items)
        or not any(request.counts)
        or type(event.delta) is not int
    ):
        raise BusinessRejected("CANCELLATION_CONFLICT")
    for item, count, left in zip(
        after.snapshot.items, request.counts, after.remaining, strict=True
    ):
        if (
            type(count) is not int
            or type(left) is not int
            or min(count, left) < 0
            or count + left > item.quantity
        ):
            raise BusinessRejected("CANCELLATION_CONFLICT")
    if event.delta != _delta(after.snapshot.items, request.counts):
        raise BusinessRejected("CANCELLATION_CONFLICT")


def _unique_cancellations(ctx: StoreContext, events):
    """One committed cancellation per store, order and base revision."""
    require_permission(ctx.role, Permission.ORDER_READ)
    seen = {}
    for event in events:
        request = event.request
        if request.store != ctx.store_id:
            continue
        _validate_cancellation(event)
        key = (request.store, request.order, request.version)
        if key in seen:
            if seen[key] != event:
                raise BusinessRejected("CANCELLATION_CONFLICT")
            continue
        seen[key] = event
        yield event


def cancellation_counts(ctx: StoreContext, events) -> dict[date, int]:
    counts = {}
    for event in _unique_cancellations(ctx, events):
        counts[event.day] = counts.get(event.day, 0) + 1
    return counts


def cancellation_totals(ctx: StoreContext, events) -> dict[date, int]:
    totals = {}
    for event in _unique_cancellations(ctx, events):
        totals[event.day] = totals.get(event.day, 0) + event.delta
    return totals
