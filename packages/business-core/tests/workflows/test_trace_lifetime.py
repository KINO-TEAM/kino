from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from restaurant.shared.idempotency import KeyReused
from restaurant.workflows.trace_lifetime import TraceBook, after_commit

from fixtures.atomic import Store

A, B, OP, REF, OTHER = (UUID(int=n) for n in range(1, 6))


def books():
    db = Store({(A, OP), (B, OP)}, datetime(2026, 1, 1, tzinfo=UTC))
    return db, TraceBook(db.session(A, OP), 2), TraceBook(db.session(B, OP), 2)


def test_failed_summary_replays_once_in_origin_store_only():
    db, a, b = books()
    until = db.now + timedelta(minutes=5)
    for book in (a, b):
        assert book.collect(REF, {"count": 3}, until)
        assert book.collect(REF, {"count": 3}, until)
        with pytest.raises(KeyReused):
            book.collect(REF, {"count": 4}, until)
    assert a.replay(unavailable=True) == 0
    assert a.results() == {} and b.results() == {}
    assert a.replay() == 1 and a.replay() == 0
    assert a.results() == {REF: 3} and b.results() == {}
    db.grants.remove((A, OP))
    with pytest.raises(PermissionError):
        a.results()
    assert b.replay() == 1


def test_restore_filters_expired_deleted_and_withdrawn_before_read_or_replay():
    db, a, b = books()
    soon = db.now + timedelta(minutes=1)
    until = soon + timedelta(minutes=5)
    for book in (a, b):
        book.collect(REF, {"count": 1}, soon)
        book.replay()
        book.collect(OTHER, {"count": 2}, until)
        book.replay(unavailable=True)
        book.backup()
    a.erase(OTHER)
    a.erase(OTHER)
    db.now = soon
    for book in (a, b):
        book.restore()
        assert not book.results()
    assert a.replay() == 0 and not a.collect(OTHER, {"count": 2}, until)
    assert b.replay() == 1 and b.results() == {OTHER: 2}
    b.withdraw()
    b.restore()
    assert not b.results() and not b.replay()
    assert not b.collect(UUID(int=88), {"count": 3}, until)
    assert not a.collect(REF, {"count": 9}, until)


def test_free_input_and_analytics_failure_never_change_order():
    db, a, _ = books()
    until = db.now + timedelta(minutes=1)
    for data in ({"count": 1, "memo": "forbidden"}, {"count": True}, {"count": "forbidden"}):
        assert not a.collect(REF, data, until)
    assert not a.collect("forbidden", {"count": 1}, until)
    assert "forbidden" not in repr((db.rows, db.keys, db.audit))
    assert a.collect(REF, {"count": 1}, until)
    assert a.collect(OTHER, {"count": 1}, until)
    assert not a.collect(UUID(int=91), {"count": 1}, until)
    with db.transaction(A, OP, "sim.order") as tx:
        tx.save(A, "order", REF, 42)

    def offline():
        raise OSError("forbidden")

    assert after_commit(42, offline) == 42
    a.withdraw()
    assert db.load(A, "order", REF) == 42
    assert not a.results()


def test_restore_lost_rows_reapplies_completion_without_rerunning_analytics():
    db, a, _ = books()
    deadline = db.now + timedelta(minutes=1)
    a.collect(REF, {"count": 2}, deadline)
    a.backup()
    assert a.replay() == 1
    db.save(A, "trace", A, {})
    a.restore()
    assert a.replay() == 0 and a.results() == {REF: 2}
    a.erase(REF)
    a.restore()
    assert a.results() == {}
