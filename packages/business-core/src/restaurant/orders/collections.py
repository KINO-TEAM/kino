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
    # Older synthetic receipts have no screen total. Only reads may omit it.
    displayed_total: Money | None = None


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
    total: Money
    version: int
    prepaid: bool

    @property
    def status(self) -> str:
        if self.prepaid:
            return "app_prepaid"
        if not self.daily:
            return "unpaid"
        return "partial" if self.outstanding else "confirmed"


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


def _valid_date(order_day, collected, at):
    return (
        type(collected) is date
        and isinstance(at, datetime)
        and at.utcoffset() is not None
        and order_day <= collected <= at.astimezone(ZoneInfo("Asia/Seoul")).date()
    )


def _check_entry(bill, row):
    if (row.store, row.order) != (bill.store, bill.order):
        raise PermissionDeniedError
    if (
        not isinstance(row.reference, UUID)
        or type(row.version) is not int
        or row.version < 1
        or type(row.correct) is not bool
        or row.confirmed is not True
        or row.method not in ("cash", "external_card")
        or not isinstance(row.amount, Money)
        or row.amount.amount <= 0
        or type(row.collected) is not date
        or row.collected < bill.order_day
        or (row.displayed_total is not None and row.displayed_total != bill.total)
        or bill.prepaid
    ):
        raise BusinessRejected("INVALID_LEDGER")


def _check_history(bill: Bill, tx) -> None:
    """Each correction supersedes one reference, never the audit trail."""
    latest = {}
    version = bill.history[0].command.version if bill.history else bill.version
    for index, event in enumerate(bill.history):
        row = event.command
        _check_entry(bill, row)
        if (
            not isinstance(event.actor, UUID)
            or row.version != version
            or row.correct is not (row.reference in latest)
            or row.amount.amount > bill.total.amount
            or not _valid_date(bill.order_day, row.collected, event.at)
        ):
            raise BusinessRejected("INVALID_LEDGER")
        latest[row.reference] = row
        version += 1
        # Each gap must be accounted for by a committed, same-price exchange.
        following = (
            bill.history[index + 1].command.version
            if index + 1 < len(bill.history)
            else bill.version
        )
        verify = getattr(tx, "exchange_at", None)
        if type(following) is not int or following < version:
            raise BusinessRejected("INVALID_LEDGER")
        while version < following:
            if not callable(verify) or verify(bill, version, index + 1) is not True:
                raise BusinessRejected("INVALID_LEDGER")
            version += 1
    if latest != {row.reference: row for row in bill.entries}:
        raise BusinessRejected("INVALID_LEDGER")


def _check(bill, store, order, tx=None):
    if not isinstance(bill, Bill):
        raise BusinessRejected("UNKNOWN_LEDGER")
    if (bill.store, bill.order) != (store, order):
        raise PermissionDeniedError
    if (
        type(bill.prepaid) is not bool
        or type(bill.version) is not int
        or bill.version < 1
        or type(bill.order_day) is not date
        or not isinstance(bill.total, Money)
    ):
        raise BusinessRejected("INVALID_LEDGER")
    seen = set()
    for row in bill.entries:
        _check_entry(bill, row)
        if row.reference in seen:
            raise BusinessRejected("INVALID_LEDGER")
        seen.add(row.reference)
    if sum(row.amount.amount for row in bill.entries) > bill.total.amount:
        raise BusinessRejected("AMOUNT_MISMATCH")
    if bill.history or any(row.displayed_total is not None for row in bill.entries):
        _check_history(bill, tx)
    return bill


@dataclass(frozen=True)
class KitchenEvidence:
    """Linked ticket and stock checked under the order lock."""

    state: str
    actual: int | None = None
    paid_exchange: bool = False


def change_evidence(tx, command) -> KitchenEvidence:
    kitchen = getattr(tx, "kitchen", None)
    evidence = kitchen(command.store, command.order) if callable(kitchen) else None
    # Older adapters can only attest to a waiting ticket.
    if evidence == "waiting":
        return KitchenEvidence("waiting")
    if not isinstance(evidence, KitchenEvidence):
        raise BusinessRejected("KITCHEN")
    if evidence.state == "done":
        if type(evidence.actual) is not int or evidence.actual < 0:
            raise BusinessRejected("KITCHEN")
    elif evidence.state not in ("waiting", "cooking", "baking") or evidence.actual is not None:
        raise BusinessRejected("KITCHEN")
    return evidence


def canonical_change(tx, command, prior):
    """Check the original key binding before dropping a completed ticket's reason."""
    completed = getattr(tx, "completed", None)
    done = callable(completed) and completed(command, prior) is True
    clean = replace(command, reason=None) if done else command
    if prior is None:
        return clean, None
    original, result = prior
    # A rejection before staff completion can still bind the supplied reason.
    compare_raw = result is None and getattr(original, "reason", None) is not None
    if original != (command if compare_raw else clean):
        raise KeyReused
    return clean, result


def require_editable(tx, command, total: Money) -> KitchenEvidence:
    """The transaction must hold the order, kitchen and bill until it commits."""
    evidence = change_evidence(tx, command)
    if evidence.state not in ("waiting", "done"):
        review = getattr(tx, "can_review_kitchen_edit", None)
        if not callable(review) or review(command) is not True:
            raise BusinessRejected("KITCHEN")
    exchange = getattr(tx, "can_review_exchange", None)
    if callable(exchange) and exchange(command) is True:
        bill = _check(tx.bill(command.store, command.order), command.store, command.order, tx)
        if (
            bill.history
            and bill.total == total
            and bill.prepaid is False
            and sum(row.amount.amount for row in bill.entries) == total.amount
        ):
            return replace(evidence, paid_exchange=True)
    require_unpaid(tx, command, total)
    return evidence


def require_unpaid(tx, command, total: Money) -> None:
    store, order = command.store, command.order
    reader = getattr(tx, "bill", None)
    bill = reader(store, order) if callable(reader) else None
    if not isinstance(bill, Bill):
        raise BusinessRejected("UNKNOWN_LEDGER")
    _check(bill, store, order, tx)
    if bill.prepaid is not False or bill.entries or bill.history:
        raise BusinessRejected("PAID")
    # An unpaid ledger is advanced together with every order revision.
    if type(bill.version) is not int or bill.version != command.version or bill.total != total:
        raise BusinessRejected("STALE_LEDGER")


def collection_ledger(ctx: StoreContext, repository: CollectionRepository, order: UUID) -> Ledger:
    require_permission(ctx.role, Permission.ORDER_READ)
    with repository.transaction() as tx:
        return locked_collection_ledger(ctx, tx, order)


def locked_collection_ledger(ctx: StoreContext, tx: CollectionTransaction, order: UUID) -> Ledger:
    require_permission(ctx.role, Permission.ORDER_READ)
    bill = _check(tx.load(ctx.store_id, order), ctx.store_id, order, tx)
    daily = {}
    for row in bill.entries:
        daily[row.collected] = daily.get(row.collected, 0) + row.amount.amount
    outstanding = 0 if bill.prepaid else bill.total.amount - sum(daily.values())
    return Ledger(bill.order_day, daily, outstanding, bill.total, bill.version, bill.prepaid)


def _apply(bill, cmd, actor, at, tx):
    if not _valid_date(bill.order_day, cmd.collected, at):
        raise BusinessRejected("INVALID_DATE")
    if bill.prepaid or not cmd.confirmed or cmd.method not in ("cash", "external_card"):
        raise BusinessRejected("UNCONFIRMED")
    if cmd.version != bill.version:
        raise BusinessRejected("VERSION_CONFLICT")
    if cmd.displayed_total != bill.total:
        raise BusinessRejected("AMOUNT_MISMATCH")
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
        tx,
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
        or not isinstance(cmd.displayed_total, Money)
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
                if (
                    result.version != cmd.version + 1
                    or result.total != cmd.displayed_total
                    or not result.history
                    or result.history[-1].actor != ctx.user.id
                    or result.history[-1].command != cmd
                    or cmd not in result.entries
                ):
                    raise BusinessRejected("INVALID_RECEIPT")
                return _check(result, ctx.store_id, cmd.order, tx)
        bill = _check(tx.load_for_update(ctx.store_id, cmd.order), ctx.store_id, cmd.order, tx)
        try:
            result = _apply(bill, cmd, ctx.user.id, tx.now(), tx)
        except BusinessRejected as exc:
            failure = exc
            tx.record(scope, cmd, None, expected=bill.version)
        else:
            tx.record(scope, cmd, result, expected=bill.version)
            return result
    raise failure
