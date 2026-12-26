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
    correction_version: int | None = None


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
    correction_version: int | None = None


@dataclass(frozen=True)
class IssueAudit:
    actor: UUID
    store: UUID
    order: UUID
    kind: str
    original: UUID | None
    outcome: str
    slip: UUID | None
    correction_version: int | None = None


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
    rows = [r for r in _rows(ctx, tx, request.order) if r.content.kind == request.kind]
    version = request.correction_version
    if request.original is None:
        if rows or version is not None:
            raise BusinessRejected("ORIGINAL_REQUIRED")
        return _snapshot(ctx, tx, request)

    originals = [r for r in rows if r.original is None]
    if len(originals) != 1:
        raise BusinessRejected("UNKNOWN_ORIGINAL")
    original = originals[0]
    if version is None:
        # A reprint always keeps the selected snapshot, even after further revisions.
        for row in rows:
            if row.id == request.original and (
                row == original
                or (row.original == original.id and row.correction_version == row.content.version)
            ):
                return row.content
        raise BusinessRejected("UNKNOWN_ORIGINAL")
    if original.id != request.original:
        raise BusinessRejected("UNKNOWN_ORIGINAL")
    if version <= max(r.content.version for r in rows):
        raise BusinessRejected("STALE_CORRECTION")
    content = _snapshot(ctx, tx, request)
    if content.version != version or content.number != original.content.number:
        raise BusinessRejected("STALE_CORRECTION")
    return content


def _snapshot(ctx, tx, request):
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
    if request.correction_version is not None and (
        type(request.correction_version) is not int or request.correction_version <= 0
    ):
        raise BusinessRejected("INVALID_CORRECTION")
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
                    request.correction_version,
                )
            )
        else:
            # Only explicit synthetic output evidence can mean printed.
            evidence = tx.evidence(scope, request)
            status = evidence if evidence in ("printed", "failed") else "unknown"
            result = Slip(
                uuid4(),
                ctx.store_id,
                request.order,
                ctx.user.id,
                request.original,
                content,
                status,
                request.correction_version,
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
                    request.correction_version,
                )
            )
            return result
    raise failure
