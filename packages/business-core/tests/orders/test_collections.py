from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime
from threading import Lock
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, PermissionDeniedError, Role
from restaurant.orders.public import Bill, Confirmation, collection_ledger, confirm_collection
from restaurant.shared.idempotency import BusinessRejected, InProgress, KeyReused
from restaurant.shared.money import Money

A, B, ORDER, USER, REF = (UUID(int=i) for i in range(1, 6))
day = date(2026, 1, 1)
later = date(2026, 1, 2)
request = Confirmation(
    A, ORDER, REF, 1, later, "cash", Money.won(7000), True, displayed_total=Money.won(10000)
)


def ctx(store):
    return SimpleNamespace(store_id=store, role=Role.OWNER, user=AuthenticatedUser(USER))


class Memory:
    def __init__(self):
        self.rows = {(s, ORDER): Bill(s, ORDER, day, Money.won(10000)) for s in (A, B)}
        self.keys = {}
        self.events = []
        self.allowed = True
        self.guard = Lock()
        self.active = set()
        self.serial = Lock()

    @contextmanager
    def transaction(self, scope=None):
        with self.guard:
            if scope is not None:
                if scope in self.active:
                    raise InProgress
                self.active.add(scope)
        try:
            with self.serial, self.atomic():
                yield self
        finally:
            if scope is not None:
                with self.guard:
                    self.active.remove(scope)

    @contextmanager
    def atomic(self):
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

    def load_for_update(self, store, order):
        return self.load(store, order)

    def record(self, scope, command, result, *, expected):
        if self.load(command.store, command.order).version != expected:
            raise BusinessRejected("VERSION_CONFLICT")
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
    assert (first.total, first.version, first.status) == (Money.won(10000), 2, "partial")
    correction = replace(
        request, version=2, amount=Money.won(10000), method="external_card", correct=True
    )
    run(db, correction, key="correct")
    run(db, correction, key="correct")
    result = collection_ledger(ctx(A), db, ORDER)
    assert result.daily == {later: 10000} and result.outstanding == 0
    assert result.status == "confirmed"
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
    assert ledger.status == "app_prepaid"


def test_synthetic_read_only_staff_cannot_confirm():
    db = Memory()
    staff = ctx(A)
    staff.role = Role.STAFF
    assert collection_ledger(staff, db, ORDER).outstanding == 10000
    assert collection_ledger(staff, db, ORDER).status == "unpaid"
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


def test_inflight_conflict_then_replay_and_stale_writer():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from restaurant.shared.idempotency import InProgress

    db = Memory()
    started, release = Event(), Event()
    original = db.record

    def pause(*args, **kwargs):
        if not started.is_set():
            started.set()
            assert release.wait(3)
        return original(*args, **kwargs)

    db.record = pause
    with ThreadPoolExecutor(3) as pool:
        first = pool.submit(run, db)
        assert started.wait(2)
        second = pool.submit(run, db, request, A, "another")
        try:
            with pytest.raises(InProgress):
                pool.submit(run, db).result(timeout=2)
        finally:
            release.set()
        assert first.result() == run(db)
        with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
            second.result()
    assert len(db.events) == 1


def test_future_receipt_rejected():
    with pytest.raises(BusinessRejected, match="INVALID_DATE"):
        run(Memory(), replace(request, collected=date(2026, 1, 3)))


def test_amount_without_displayed_total_is_not_proof_of_partial_collection():
    db = Memory()
    missing = Confirmation(A, ORDER, REF, 1, later, "cash", Money.won(7000), True)
    with pytest.raises(BusinessRejected, match="INVALID_INPUT"):
        run(db, missing)
    assert not db.events


def test_displayed_total_is_bound_to_both_failed_and_successful_keys():
    db = Memory()
    stale = replace(request, displayed_total=Money.won(7000))
    with pytest.raises(BusinessRejected, match="AMOUNT_MISMATCH"):
        run(db, stale)
    with pytest.raises(KeyReused):
        run(db)
    assert not db.events
    assert run(db, key="new") == run(db, key="new")
    with pytest.raises(KeyReused):
        run(db, stale, key="new")
    assert len(db.events) == 1


def test_replay_requires_the_original_actor_and_audited_confirmation():
    db = Memory()
    result = run(db)
    scope, command, _ = db.events[0]
    for history in ((), (replace(result.history[0], actor=UUID(int=77)),)):
        db.keys[scope] = (command, replace(result, history=history))
        with pytest.raises(BusinessRejected, match="INVALID_RECEIPT"):
            run(db)
    assert len(db.events) == 1


def test_recovery_never_uses_a_superseded_receipt_as_the_current_balance():
    db = Memory()
    original = run(db)
    correction = replace(request, version=2, amount=Money.won(9000), correct=True)
    latest = run(db, correction, key="correct")
    assert run(db) == original
    assert collection_ledger(ctx(A), db, ORDER).outstanding == 1000
    db.rows[A, ORDER] = replace(latest, entries=original.entries)
    with pytest.raises(BusinessRejected, match="INVALID_LEDGER"):
        collection_ledger(ctx(A), db, ORDER)
    with pytest.raises(BusinessRejected, match="INVALID_LEDGER"):
        run(db, replace(correction, version=3), key="again")
    assert len(db.events) == 2


def test_reader_can_cross_check_old_audited_entries_without_inventing_a_screen_total():
    db = Memory()
    first = run(db)
    old = replace(request, displayed_total=None)
    audit = replace(first.history[0], command=old)
    db.rows[A, ORDER] = replace(first, entries=(old,), history=(audit,))
    assert collection_ledger(ctx(A), db, ORDER).outstanding == 3000
    db.rows[A, ORDER] = replace(db.rows[A, ORDER], history=(replace(audit, at=None),))
    with pytest.raises(BusinessRejected, match="INVALID_LEDGER"):
        collection_ledger(ctx(A), db, ORDER)
