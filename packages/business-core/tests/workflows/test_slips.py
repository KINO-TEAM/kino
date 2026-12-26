from contextlib import contextmanager
from datetime import date
from threading import Lock
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, PermissionDeniedError, Role
from restaurant.orders.public import Bill, Confirmation, collection_ledger
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.shared.money import Money
from restaurant.workflows.slips import Issue, SlipSource, history, issue

A, B, ORDER, USER, REF = (UUID(int=n) for n in range(1, 6))


def ctx(s):
    return SimpleNamespace(user=AuthenticatedUser(USER), role=Role.OWNER, store_id=s)


class Memory:
    def __init__(self):
        self.rows = []
        self.audit_log = []
        self.keys = {}
        self.results = {}
        self.lock = Lock()
        day = date(2026, 1, 1)
        self.bills = {
            s: Bill(
                s,
                ORDER,
                day,
                Money.won(9000),
                entries=(Confirmation(s, ORDER, REF, 1, day, "cash", Money.won(9000), True),),
            )
            for s in (A, B)
        }

    @contextmanager
    def transaction(self):
        with self.lock:
            before = self.rows.copy(), self.keys.copy(), self.audit_log.copy()
            try:
                yield self
            except Exception:
                self.rows, self.keys, self.audit_log = before
                raise

    def audit(self, entry):
        self.audit_log.append(entry)

    def evidence(self, scope, request):
        return self.results.get((scope, request))

    def load(self, store, order):
        return self.bills[store]

    def allowed(self, ctx):
        return ctx.role == Role.OWNER

    def source(self, store, order):
        return SlipSource(store, order, 42, 1, 2, self.bills[store].total)

    def prior(self, scope):
        return self.keys.get(scope)

    def list_for(self, store, order):
        return [r for r in self.rows if r.store == store and r.order == order]

    def record(self, scope, request, result):
        self.keys[scope] = (request, result)
        if result:
            self.rows.append(result)


def run(db, s=A, kind="customer", original=None, key="same", actor_store=None):
    return issue(ctx(actor_store or s), db, Issue(s, ORDER, kind, original), key=key)


def test_scope_and_single_issue():
    db = Memory()
    with pytest.raises(PermissionDeniedError):
        run(db, actor_store=B)
    a = run(db)
    assert a == run(db)
    assert run(db, B).id != a.id
    with pytest.raises(KeyReused):
        run(db, kind="kitchen")
    with pytest.raises(BusinessRejected):
        run(db, B, original=a.id, key="foreign")
    assert history(ctx(A), db, ORDER) == (a,)


@pytest.mark.parametrize("kind", ["customer", "kitchen", "delivery"])
def test_unconfirmed_failed_and_reissued_without_new_collection(kind):
    db = Memory()
    before = collection_ledger(ctx(A), db, ORDER)
    first = run(db, kind=kind)
    assert first.status == "unknown"
    db.results[((A, USER, "sim.issue", "failed"), Issue(A, ORDER, kind, first.id))] = "failed"
    failed = run(db, kind=kind, original=first.id, key="failed")
    assert failed.status == "failed"
    db.results[((A, USER, "sim.issue", "again"), Issue(A, ORDER, kind, first.id))] = "printed"
    copy = run(db, kind=kind, original=first.id, key="again")
    assert copy.status == "printed" and copy.original == first.id and copy.content == first.content
    assert copy.content.kind == kind and copy.content.number == 42
    if kind == "kitchen":
        assert copy.content.amount is None
    assert history(ctx(A), db, ORDER) == (first, failed, copy)
    assert collection_ledger(ctx(A), db, ORDER) == before and before.outstanding == 0


def test_confirmation_is_bound_to_one_attempt_only():
    db = Memory()
    db.results[((A, USER, "sim.issue", "same"), Issue(A, ORDER, "customer"))] = "printed"
    first = run(db)
    assert first.status == "printed"
    assert run(db, original=first.id, key="retry").status == "unknown"


def test_immutable_audit_and_rollback():
    db = Memory()
    first = run(db)
    run(db)
    with pytest.raises(BusinessRejected, match="ORIGINAL_REQUIRED"):
        run(db, key="other")
    assert [(r.actor, r.store, r.order, r.outcome, r.slip) for r in db.audit_log] == [
        (USER, A, ORDER, "unknown", first.id),
        (USER, A, ORDER, "ORIGINAL_REQUIRED", None),
    ]

    def fail(entry):
        db.audit_log.append(entry)
        raise RuntimeError("unavailable")

    db.audit = fail
    with pytest.raises(RuntimeError):
        run(db, original=first.id, key="retry")
    assert len(db.audit_log) == 2 and db.rows == [first] and len(db.keys) == 2


def test_missing_order_is_not_issued():
    db = Memory()
    db.source = lambda *_: None
    with pytest.raises(BusinessRejected, match="ORDER_NOT_FOUND"):
        run(db)
    assert not db.rows
