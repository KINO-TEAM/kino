import json
from contextlib import nullcontext
from dataclasses import replace

import pytest
from restaurant.access.public import Permission, PermissionDeniedError
from restaurant.orders.public import collection_ledger
from restaurant.shared.money import Money
from restaurant.workflows.operating import Operations, ProductionMap
from restaurant.workflows.operation_codec import dumps, loads
from restaurant.workflows.slips import Issue, SlipSource, issue

from .test_slips import ORDER, USER, A, B, Memory, ctx, run


def reconnect(monkeypatch, db, rows):
    # Round-trip the actual saved tuple while keeping the DB session out of unit tests.
    saved = json.loads(dumps(tuple(rows)))
    context = ctx(A)

    def open_read(self, permission, *, read_only):
        assert permission == Permission.ORDER_READ and read_only
        return nullcontext((context, db))

    def load(store, category, order):
        assert (store, category, order) == (A, "slips", ORDER)
        return loads(saved, store)

    def check(store, actor):
        assert (store, actor) == (A, USER)

    monkeypatch.setattr(Operations, "_open", open_read)
    monkeypatch.setattr(db, "load", load)
    monkeypatch.setattr(db, "check", check, raising=False)
    return Operations(None, context.user, A, ProductionMap(A, {}, {}, {}), can_issue=db.allowed)


def test_reconnected_history_preserves_snapshot_links_and_collection(monkeypatch):
    db = Memory()
    before = collection_ledger(ctx(A), db, ORDER)
    original = run(db)
    run(db, kind="kitchen", key="kitchen")
    run(db, kind="delivery", key="delivery")
    db.source = lambda s, o: SlipSource(s, o, 42, 2, 3, Money.won(23000))
    corrected = issue(ctx(A), db, Issue(A, ORDER, "customer", original.id, 2), key="correct")
    db.results[((A, USER, "sim.issue", "retry"), Issue(A, ORDER, "customer", corrected.id))] = (
        "failed"
    )
    run(db, original=corrected.id, key="retry")
    run(db, original=original.id, key="old")
    rows = tuple(db.rows)
    with monkeypatch.context() as patch:
        session = reconnect(patch, db, rows)
        entries = session.slip_history(ORDER)
        assert entries == replace(session).slip_history(ORDER)
        assert tuple(e.slip for e in entries) == rows
        assert [(e.slip.content.kind, e.action, e.attempt, e.slip.status) for e in entries] == [
            ("customer", "original", 1, "unknown"),
            ("kitchen", "original", 1, "unknown"),
            ("delivery", "original", 1, "unknown"),
            ("customer", "correction", 2, "unknown"),
            ("customer", "reprint", 3, "failed"),
            ("customer", "reprint", 4, "unknown"),
        ]
        assert entries[4].original_id == original.id
        assert entries[4].slip.original == corrected.id
        assert entries[5].slip.content == original.content
    assert collection_ledger(ctx(A), db, ORDER) == before
    assert tuple(db.rows) == rows


def test_history_requires_permission_even_when_empty(monkeypatch):
    session = reconnect(monkeypatch, Memory(), ())
    assert session.slip_history(ORDER) == ()
    with pytest.raises(PermissionDeniedError):
        replace(session, can_issue=None).slip_history(ORDER)


@pytest.mark.parametrize("fields", [{"store": B}, {"order": B}])
def test_foreign_rows_are_rejected(monkeypatch, fields):
    db = Memory()
    session = reconnect(monkeypatch, db, [replace(run(db), **fields)])
    with pytest.raises(PermissionError if "store" in fields else PermissionDeniedError):
        session.slip_history(ORDER)
