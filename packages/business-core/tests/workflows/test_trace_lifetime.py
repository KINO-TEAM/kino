from dataclasses import replace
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


@pytest.mark.parametrize("source", ["other_store", "other_ref"])
def test_restore_rejects_misplaced_evidence_even_with_a_valid_count(source):
    db, a, b = books()
    assert a.collect(REF, {"count": 3}, db.now + timedelta(minutes=5))
    a.replay()
    a.backup()
    image = db.load(A, "trace-backup", A)
    if source == "other_ref":
        db.save(A, "trace-backup", A, {OTHER: image[REF]})
        target = a
    else:
        db.save(B, "trace-backup", B, image)
        target = b
    with pytest.raises(PermissionError):
        target.restore()
    assert b.results() == {} and a.results() == {REF: 3}


def test_lost_rows_cannot_transfer_a_completed_replay_to_another_input():
    db, a, _ = books()
    deadline = db.now + timedelta(minutes=1)
    assert a.collect(REF, {"count": 2}, deadline)
    a.backup()
    assert a.replay() == 1
    db.save(A, "trace", A, {})
    with pytest.raises(KeyReused):
        a.collect(REF, {"count": 7}, deadline)
    assert a.results() == {}
    a.restore()
    assert a.results() == {REF: 2} and a.replay() == 0


def test_restore_does_not_trust_completion_from_a_different_replay():
    db, a, _ = books()
    source, previous, _ = books()
    for book in (a, previous):
        assert book.collect(REF, {"count": 2}, db.now + timedelta(minutes=1))
    previous.replay()
    previous.backup()
    db.save(A, "trace-backup", A, source.load(A, "trace-backup", A))
    db.save(A, "trace", A, {})
    a.restore()
    assert a.results() == {}
    assert a.replay() == 1 and a.results() == {REF: 2}


def test_a_changed_backup_cannot_inherit_a_replayed_refs_approval():
    db, a, _ = books()
    assert a.collect(REF, {"count": 2}, db.now + timedelta(minutes=1))
    a.replay()
    a.backup()
    row = db.load(A, "trace-backup", A)[REF]
    db.save(A, "trace-backup", A, {REF: replace(row, count=7)})
    db.save(A, "trace", A, {})
    with pytest.raises(KeyReused):
        a.restore()
    assert not a.results()


def test_erase_without_receipt_blocks_even_an_older_backup_in_that_store_only():
    db, a, b = books()
    deadline = db.now + timedelta(minutes=1)
    for book in (a, b):
        assert book.collect(REF, {"count": 2}, deadline)
        book.backup()
    image = db.load(A, "trace-backup", A)
    db.save(A, "trace-receipts", A, {})
    db.grants.remove((A, OP))
    with pytest.raises(PermissionError):
        a.erase(REF)
    db.grants.add((A, OP))
    with pytest.raises(KeyReused):
        a.results()
    a.erase(REF)
    assert db.load(A, "trace", A) == db.load(A, "trace-backup", A) == {}
    db.save(A, "trace-backup", A, image)
    a.restore()
    assert not a.replay() and not a.collect(REF, {"count": 2}, deadline)
    b.restore()
    assert b.replay() == 1 and b.results() == {REF: 2}


def test_erase_leaves_an_unrelated_corrupt_row_for_read_and_restore_to_reject():
    db, a, _ = books()
    for ref in (REF, OTHER):
        assert a.collect(ref, {"count": 2}, db.now + timedelta(minutes=1))
    a.backup()
    image = db.load(A, "trace-backup", A)
    corrupt = replace(image[OTHER], count=7)
    db.save(A, "trace", A, {REF: image[REF], OTHER: corrupt})
    a.erase(REF)
    assert db.load(A, "trace", A) == {OTHER: corrupt}
    assert db.load(A, "trace-backup", A) == {OTHER: image[OTHER]}
    with pytest.raises(KeyReused):
        a.results()
    with pytest.raises(KeyReused):
        a.restore()


@pytest.mark.parametrize("removal", ["erase", "withdraw", "expire"])
def test_removal_also_clears_the_recovery_copy_when_live_rows_are_lost(removal):
    db, a, _ = books()
    deadline = db.now + timedelta(minutes=1)
    assert a.collect(REF, {"count": 2}, deadline)
    a.backup()
    db.save(A, "trace", A, {})
    if removal == "erase":
        a.erase(REF)
    elif removal == "withdraw":
        a.withdraw()
    else:
        db.now = deadline
    assert a.results() == {}
    assert db.load(A, "trace-backup", A) == {}
    assert not a.collect(REF, {"count": 2}, deadline + timedelta(minutes=1))
    a.restore()
    assert a.replay() == 0
