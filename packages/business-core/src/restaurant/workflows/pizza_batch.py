"""SIM-22 explicit synthetic menu variants. No catalog or past order writes."""

from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from restaurant.shared.clock import to_utc
from restaurant.shared.idempotency import BusinessRejected
from restaurant.shared.money import Money
from restaurant.workflows.rehearsal import execute


@dataclass(frozen=True)
class Price:
    store: UUID
    ref: UUID
    kind: str
    channel: str
    size: str
    version: int
    price: Money


@dataclass(frozen=True)
class Plan:
    store: UUID
    before: tuple[Price, ...]
    after: tuple[Price, ...]
    increase: Money


@dataclass(frozen=True)
class Approval:
    plan: Plan
    expires_at: datetime
    used: bool = False


def _plan(tx, store, refs, increase):
    if (
        not refs
        or len(set(refs)) != len(refs)
        or not isinstance(increase, Money)
        or not increase.amount
    ):
        raise BusinessRejected("INVALID_TARGET")
    before = []
    after = []
    for ref in refs:
        row = tx.load(store, "price", ref)
        if row is None or row.kind != "pizza" or not row.channel or not row.size:
            raise BusinessRejected("INVALID_TARGET")
        if (row.store, row.ref) != (store, ref):
            raise PermissionError
        price = row.price + increase
        if price.amount > 2**63 - 1:
            raise BusinessRejected("OVERFLOW")
        before.append(row)
        after.append(replace(row, price=price, version=row.version + 1))
    return Plan(store, tuple(before), tuple(after), increase)


def preview(session, refs, increase) -> Plan:
    with session.transaction(session.store, session.actor, "sim.price.preview") as tx:
        return _plan(tx, session.store, refs, increase)


def apply_prices(session, plan: Plan, key: str) -> Plan:
    def apply(tx, command):
        approval = tx.load(session.store, "price-approval", session.actor)
        if (
            approval is None
            or approval.used
            or approval.plan != command
            or to_utc(tx.now) >= to_utc(approval.expires_at)
        ):
            raise PermissionError
        refs = tuple(row.ref for row in command.before)
        if _plan(tx, session.store, refs, command.increase) != command:
            raise BusinessRejected("STALE")
        for row in command.after:
            tx.save(session.store, "price", row.ref, row)
        tx.save(session.store, "price-approval", session.actor, replace(approval, used=True))
        return command

    return execute(session, "sim.price.apply", plan, key, apply)
