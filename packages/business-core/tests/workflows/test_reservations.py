from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

import pytest
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.reservations import Booking, book, release

from fixtures.atomic import Store

A, B, USER, REF = (UUID(int=i) for i in range(1, 5))
at = datetime(2026, 1, 1, 18, tzinfo=UTC)
cmd = Booking(A, REF, 0, at)


def setup():
    return Store({(A, USER), (B, USER)}, at - timedelta(hours=2), cutoff=time(4))


def test_scope_key_and_timezone():
    db = setup()
    a, b = db.session(A, USER), db.session(B, USER)
    with pytest.raises(PermissionError):
        book(b, cmd, "create")
    first = book(a, cmd, "create")
    assert first == book(a, cmd, "create")
    assert first.day == date(2026, 1, 1) and first.due == at - timedelta(minutes=30)
    assert book(b, replace(cmd, store=B), "create").store == B
    with pytest.raises(KeyReused):
        book(a, replace(cmd, minutes=10), "create")
    assert len(db.audit) == 2


def test_reschedule_stale_alert_and_restart():
    db = setup()
    a = db.session(A, USER)
    first = book(a, cmd, "create")
    second = book(a, replace(cmd, version=1, at=at + timedelta(hours=1), minutes=10), "move")
    assert second.day == date(2026, 1, 2)
    db.now = first.due
    with pytest.raises(BusinessRejected, match="STALE"):
        release(a, first, "old")
    with pytest.raises(BusinessRejected, match="EARLY"):
        release(a, second, "new")
    db.now = second.due
    alert = release(a, second, "new")
    assert alert == release(db.session(A, USER), second, "new")
    assert db.events == [alert]


def test_cancel_and_change_compete():
    db = setup()
    a = db.session(A, USER)
    first = book(a, cmd, "create")

    def race(cancel):
        try:
            return book(a, replace(cmd, version=1, cancel=cancel, minutes=15), str(cancel)).version
        except BusinessRejected as exc:
            return exc.code

    with ThreadPoolExecutor(2) as pool:
        assert set(pool.map(race, [True, False])) == {2, "STALE"}
    db.now = at
    with pytest.raises(BusinessRejected, match="STALE"):
        release(a, first, "old")
    assert not db.events


def test_cancel_retires_already_queued_version():
    db = setup()
    a = db.session(A, USER)
    first = book(a, cmd, "create")
    db.now = first.due
    release(a, first, "due")
    cancelled = book(a, replace(cmd, version=1, cancel=True), "cancel")
    assert cancelled.due is None
    assert not db.events
    with pytest.raises(BusinessRejected, match="STALE"):
        release(a, cancelled, "late")
