"""SIM-12 synthetic manual confirmations only. No provider, settlement or refund."""

from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from restaurant.access.public import (
    Permission,
    PermissionDeniedError,
    Role,
    StoreContext,
    require_permission,
)
from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key
from restaurant.shared.money import Money


@dataclass(frozen=True)
class Confirmation:
    store: UUID
    order: UUID
    reference: UUID
    version: int
    collected: date
    method: str
    amount: Money
    confirmed: bool
    correct: bool = False


@dataclass(frozen=True)
class CollectionAudit:
    actor: UUID
    at: datetime
    command: Confirmation


@dataclass(frozen=True)
class Bill:
    store: UUID
    order: UUID
    order_day: date
    total: Money
    version: int = 1
    entries: tuple[Confirmation, ...] = ()
    prepaid: bool = False
    history: tuple[CollectionAudit, ...] = ()


@dataclass(frozen=True)
class Ledger:
    order_day: date
    daily: dict[date, int]
    outstanding: int


Scope = tuple[UUID, UUID, str, str]


class CollectionTransaction(Protocol):
    def now(self) -> datetime: ...
    def authorized(self, ctx: StoreContext) -> bool: ...
    def confirmation_roles(self, store: UUID) -> set[Role]: ...
    def prior(self, scope: Scope) -> tuple[Confirmation, Bill | None] | None: ...
    def load(self, store: UUID, order: UUID) -> Bill: ...
    def load_for_update(self, store: UUID, order: UUID) -> Bill: ...
    def record(
        self, scope: Scope, command: Confirmation, result: Bill | None, *, expected: int
    ) -> None:
        """Compare version before writing bill, audit and unique scoped receipt, or raise."""
        ...


class CollectionRepository(Protocol):
    def transaction(
        self, scope: Scope | None = None
    ) -> AbstractContextManager[CollectionTransaction]:
        """Reserve scope until commit. Raise InProgress (409) for an in-flight key."""
        ...


def _check(bill, store, order):
    if (bill.store, bill.order) != (store, order):
        raise PermissionDeniedError
    if any((e.command.store, e.command.order) != (store, order) for e in bill.history):
        raise PermissionDeniedError
    seen = set()
    total = 0
    for row in bill.entries:
        if (row.store, row.order) != (store, order):
            raise PermissionDeniedError
        if (
            row.reference in seen
            or row.confirmed is not True
            or row.method not in ("cash", "external_card")
            or not isinstance(row.amount, Money)
            or row.amount.amount <= 0
            or bill.prepaid
        ):
            raise BusinessRejected("INVALID_LEDGER")
        seen.add(row.reference)
        total += row.amount.amount
    if total > bill.total.amount:
        raise BusinessRejected("AMOUNT_MISMATCH")
    return bill


def require_editable(tx, command, total: Money) -> None:
    """The transaction must hold the order, kitchen and bill until it commits."""
    store, order = command.store, command.order
    kitchen = getattr(tx, "kitchen", None)
    if not callable(kitchen) or kitchen(store, order) != "waiting":
        raise BusinessRejected("KITCHEN")
    reader = getattr(tx, "bill", None)
    bill = reader(store, order) if callable(reader) else None
    if not isinstance(bill, Bill):
        raise BusinessRejected("UNKNOWN_LEDGER")
    _check(bill, store, order)
    if bill.prepaid is not False or bill.entries or bill.history:
        raise BusinessRejected("PAID")
    # An unpaid ledger is advanced together with every order revision.
    if type(bill.version) is not int or bill.version != command.version or bill.total != total:
        raise BusinessRejected("STALE_LEDGER")


def collection_ledger(ctx: StoreContext, repository: CollectionRepository, order: UUID) -> Ledger:
    require_permission(ctx.role, Permission.ORDER_READ)
    with repository.transaction() as tx:
        bill = _check(tx.load(ctx.store_id, order), ctx.store_id, order)
        daily = {}
        for row in bill.entries:
            daily[row.collected] = daily.get(row.collected, 0) + row.amount.amount
        return Ledger(
            bill.order_day, daily, 0 if bill.prepaid else bill.total.amount - sum(daily.values())
        )


def _apply(bill, cmd, actor, at):
    if (
        at.utcoffset() is None
        or not bill.order_day <= cmd.collected <= at.astimezone(ZoneInfo("Asia/Seoul")).date()
    ):
        raise BusinessRejected("INVALID_DATE")
    if bill.prepaid or not cmd.confirmed or cmd.method not in ("cash", "external_card"):
        raise BusinessRejected("UNCONFIRMED")
    if cmd.version != bill.version:
        raise BusinessRejected("VERSION_CONFLICT")
    retained = tuple(c for c in bill.entries if c.reference != cmd.reference)
    if (len(retained) != len(bill.entries)) != cmd.correct:
        raise BusinessRejected("UNKNOWN_REFERENCE" if cmd.correct else "DUPLICATE")
    return _check(
        replace(
            bill,
            entries=(*retained, cmd),
            version=bill.version + 1,
            history=(*bill.history, CollectionAudit(actor, at, cmd)),
        ),
        cmd.store,
        cmd.order,
    )


def confirm_collection(
    ctx: StoreContext, repository: CollectionRepository, cmd: Confirmation, *, key: str
) -> Bill:
    """Serialize order and key, recording operator, receipt and history in one transaction."""
    require_permission(ctx.role, Permission.ORDER_CREATE)
    if cmd.store != ctx.store_id:
        raise PermissionDeniedError
    validate_key(key)
    if (
        type(cmd.confirmed) is not bool
        or type(cmd.correct) is not bool
        or type(cmd.version) is not int
        or cmd.version < 1
        or type(cmd.collected) is not date
        or not isinstance(cmd.reference, UUID)
        or not isinstance(cmd.order, UUID)
        or not isinstance(cmd.amount, Money)
    ):
        raise BusinessRejected("INVALID_INPUT")
    scope = (ctx.store_id, ctx.user.id, "sim.collection", key)
    with repository.transaction(scope) as tx:
        # Explicit simulation grant only. D11 remains open for production.
        if ctx.role not in tx.confirmation_roles(ctx.store_id) or tx.authorized(ctx) is not True:
            raise PermissionDeniedError
        prior = tx.prior(scope)
        if prior is not None:
            original, result = prior
            if original != cmd:
                raise KeyReused
            if result is not None:
                if result.version != cmd.version + 1 or cmd not in result.entries:
                    raise BusinessRejected("INVALID_RECEIPT")
                return _check(result, ctx.store_id, cmd.order)
        bill = _check(tx.load_for_update(ctx.store_id, cmd.order), ctx.store_id, cmd.order)
        try:
            result = _apply(bill, cmd, ctx.user.id, tx.now())
        except BusinessRejected as exc:
            failure = exc
            tx.record(scope, cmd, None, expected=bill.version)
        else:
            tx.record(scope, cmd, result, expected=bill.version)
            return result
    raise failure
