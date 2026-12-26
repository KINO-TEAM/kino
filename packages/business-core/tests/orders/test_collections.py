from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, PermissionDeniedError, Role
from restaurant.orders.public import Bill, Confirmation, collection_ledger, confirm_collection
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.shared.money import Money

A, B, ORDER, USER, REF = (UUID(int=i) for i in range(1, 6))
day = date(2026, 1, 1)
later = date(2026, 1, 2)
request = Confirmation(A, ORDER, REF, 1, later, "cash", Money.won(7000), True)


def ctx(store):
    return SimpleNamespace(store_id=store, role=Role.OWNER, user=AuthenticatedUser(USER))


class Memory:
    def __init__(self):
        self.rows = {(s, ORDER): Bill(s, ORDER, day, Money.won(10000)) for s in (A, B)}
        self.keys = {}
        self.events = []
        self.allowed = True

    @contextmanager
    def transaction(self):
        before = self.rows.copy(), self.keys.copy(), self.events.copy()
        try:
            yield self
        except Exception:
            self.rows, self.keys, self.events = before
            raise

    def now(self):
        return datetime(2026, 1, 2, 12, tzinfo=UTC)

    def confirmation_roles(self, store):
        return {Role.OWNER}

    def authorized(self, ctx):
        return self.allowed

    def load(self, store, order):
        return self.rows[store, order]

    def prior(self, scope):
        return self.keys.get(scope)

    def record(self, scope, command, result):
        self.keys[scope] = (command, result)
        if result:
            self.events.append((scope, command, result))
            self.rows[result.store, result.order] = result


def run(db, cmd=request, s=A, key="same"):
    return confirm_collection(ctx(s), db, cmd, key=key)


def test_store_and_duplicate():
    db = Memory()
    with pytest.raises(PermissionDeniedError):
        run(db, s=B)
    assert run(db) == run(db)
    assert collection_ledger(ctx(B), db, ORDER).outstanding == 10000
    assert run(db, replace(request, store=B), B).store == B
    with pytest.raises(KeyReused):
        run(db, replace(request, method="external_card"))
    with pytest.raises(BusinessRejected, match="DUPLICATE"):
        run(db, replace(request, version=2), key="repeat")
    assert len(db.events) == 2


@pytest.mark.parametrize(
    "patch",
    [
        dict(confirmed=False),
        dict(method="unknown"),
        dict(method="app_prepaid"),
        dict(amount=Money.won(11000)),
        dict(version=True),
    ],
)
def test_no_implicit_confirmation(patch):
    db = Memory()
    with pytest.raises(BusinessRejected):
        run(db, replace(request, **patch))
    assert collection_ledger(ctx(A), db, ORDER).daily == {}
    assert not db.events


def test_daily_projection_replaces_original_without_double_count():
    db = Memory()
    run(db)
    first = collection_ledger(ctx(A), db, ORDER)
    assert first.order_day == day and first.daily == {later: 7000} and first.outstanding == 3000
    correction = replace(
        request, version=2, amount=Money.won(10000), method="external_card", correct=True
    )
    run(db, correction, key="correct")
    run(db, correction, key="correct")
    result = collection_ledger(ctx(A), db, ORDER)
    assert result.daily == {later: 10000} and result.outstanding == 0
    assert len(db.events) == 2
    db.allowed = False
    with pytest.raises(PermissionDeniedError):
        run(db, correction, key="correct")


def test_app_prepaid_is_not_manually_collected_or_outstanding():
    db = Memory()
    db.rows[A, ORDER] = replace(db.rows[A, ORDER], prepaid=True)
    with pytest.raises(BusinessRejected, match="UNCONFIRMED"):
        run(db)
    ledger = collection_ledger(ctx(A), db, ORDER)
    assert ledger.daily == {} and ledger.outstanding == 0 and not db.events


def test_synthetic_read_only_staff_cannot_confirm():
    db = Memory()
    staff = ctx(A)
    staff.role = Role.STAFF
    assert collection_ledger(staff, db, ORDER).outstanding == 10000
    with pytest.raises(PermissionDeniedError):
        confirm_collection(staff, db, request, key="no")
    assert not db.events


def test_correction_keeps_original_actor_and_timestamp():
    db = Memory()
    run(db)
    correction = replace(request, version=2, amount=Money.won(9000), correct=True)
    bill = run(db, correction, key="correct")
    assert [entry.command for entry in bill.history] == [request, correction]
    assert all(entry.actor == USER and entry.at == db.now() for entry in bill.history)
    assert bill.entries == (correction,)
