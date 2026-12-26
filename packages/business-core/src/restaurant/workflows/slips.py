"""SIM-17 synthetic copy history. No device calls and no payment write interface."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from restaurant.access.public import (
    Permission,
    PermissionDeniedError,
    StoreContext,
    require_permission,
)
from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key
from restaurant.shared.money import Money


@dataclass(frozen=True)
class SlipSource:
    store: UUID
    order: UUID
    number: int
    version: int
    quantity: int
    total: Money


@dataclass(frozen=True)
class Issue:
    store: UUID
    order: UUID
    kind: str
    original: UUID | None = None


@dataclass(frozen=True)
class Content:
    kind: str
    number: int
    version: int
    quantity: int
    amount: Money | None


@dataclass(frozen=True)
class Slip:
    id: UUID
    store: UUID
    order: UUID
    actor: UUID
    original: UUID | None
    content: Content
    status: str


@dataclass(frozen=True)
class IssueAudit:
    actor: UUID
    store: UUID
    order: UUID
    kind: str
    original: UUID | None
    outcome: str
    slip: UUID | None


def _rows(ctx, tx, order):
    rows = tuple(tx.list_for(ctx.store_id, order))
    if any(r.store != ctx.store_id or r.order != order for r in rows):
        raise PermissionDeniedError
    return rows


def history(ctx: StoreContext, repo, order: UUID) -> tuple[Slip, ...]:
    require_permission(ctx.role, Permission.ORDER_READ)
    with repo.transaction() as tx:
        if tx.allowed(ctx) is not True:
            raise PermissionDeniedError
        return _rows(ctx, tx, order)


def _copy(ctx, tx, request):
    originals = [
        r
        for r in _rows(ctx, tx, request.order)
        if r.content.kind == request.kind and r.original is None
    ]
    if request.original is not None:
        if len(originals) != 1 or originals[0].id != request.original:
            raise BusinessRejected("UNKNOWN_ORIGINAL")
        return originals[0].content
    if originals:
        raise BusinessRejected("ORIGINAL_REQUIRED")
    source = tx.source(ctx.store_id, request.order)
    if source is None:
        raise BusinessRejected("ORDER_NOT_FOUND")
    if (source.store, source.order) != (ctx.store_id, request.order):
        raise PermissionDeniedError
    if not isinstance(source.total, Money) or any(
        type(v) is not int or v <= 0 for v in (source.quantity, source.version, source.number)
    ):
        raise BusinessRejected("INVALID_SOURCE")
    return Content(
        request.kind,
        source.number,
        source.version,
        source.quantity,
        source.total if request.kind == "customer" else None,
    )


def issue(ctx: StoreContext, repo, request: Issue, *, key: str) -> Slip:
    require_permission(ctx.role, Permission.ORDER_CREATE)
    if ctx.store_id != request.store:
        raise PermissionDeniedError
    validate_key(key)
    if request.kind not in ("customer", "kitchen", "delivery"):
        raise BusinessRejected("INVALID_KIND")
    scope = (ctx.store_id, ctx.user.id, "sim.issue", key)
    with repo.transaction() as tx:
        if tx.allowed(ctx) is not True:
            raise PermissionDeniedError
        prior = tx.prior(scope)
        if prior is not None:
            previous, result = prior
            if previous != request:
                raise KeyReused
            if result is not None:
                if (result.store, result.actor, result.order) != (
                    ctx.store_id,
                    ctx.user.id,
                    request.order,
                ):
                    raise PermissionDeniedError
                return result
        try:
            content = _copy(ctx, tx, request)
        except BusinessRejected as exc:
            failure = exc
            tx.record(scope, request, None)
            tx.audit(
                IssueAudit(
                    ctx.user.id,
                    ctx.store_id,
                    request.order,
                    request.kind,
                    request.original,
                    exc.code,
                    None,
                )
            )
        else:
            # Only explicit synthetic output evidence can mean printed.
            evidence = tx.evidence(scope, request)
            status = evidence if evidence in ("printed", "failed") else "unknown"
            result = Slip(
                uuid4(), ctx.store_id, request.order, ctx.user.id, request.original, content, status
            )
            tx.record(scope, request, result)
            tx.audit(
                IssueAudit(
                    ctx.user.id,
                    ctx.store_id,
                    request.order,
                    request.kind,
                    request.original,
                    status,
                    result.id,
                )
            )
            return result
    raise failure
