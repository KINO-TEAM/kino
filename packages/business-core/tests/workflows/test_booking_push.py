from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from uuid import UUID

import pytest
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.booking_push import Push, acknowledge, dispatch
from restaurant.workflows.reservations import Booking, book, release

from fixtures.atomic import Store

A, B, D, E, R = (UUID(int=n) for n in range(1, 6))
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def setup_push():
    db = Store({(A, D), (B, D), (A, E)}, NOW, cutoff=time(4), consent={}, online=set())
    for store in (A, B):
        db.settings["consent"][store, D] = 1
        db.settings["online"].add((store, D))
    return db


def queued(s):
    row = book(s, Booking(s.store, R, 0, NOW + timedelta(minutes=30)), "book")
    alert = release(s, row, "release")
    return Push(s.store, R, alert.version, s.actor, 1)


def test_restart_receipt_is_separate_and_bound_to_the_sending_device():
    db = setup_push()
    for store in (A, B):
        s = db.session(store, D)
        cmd = queued(s)
        with pytest.raises(BusinessRejected, match="NOT_SENT"):
            acknowledge(s, cmd, "ack")
        with pytest.raises(PermissionError):
            dispatch(db.session(B if store == A else A, D), cmd, "send")
        sent = dispatch(s, cmd, "send")
        assert sent.sent == NOW and sent.received is None
        assert dispatch(db.session(store, D), cmd, "send") == sent
        assert dispatch(s, cmd, "other") == sent
        with pytest.raises(KeyReused):
            dispatch(s, replace(cmd, version=2), "send")
        with pytest.raises(PermissionError):
            acknowledge(db.session(A, E), cmd, "stolen")
        db.now += timedelta(seconds=1)
        received = acknowledge(s, cmd, "ack")
        assert received.sent == sent.sent and received.received == db.now
        assert acknowledge(s, cmd, "ack") == received
        db.now = NOW
    assert len([k for k in db.rows if k[1] == "booking-push"]) == 2


def test_withdrawal_offline_and_new_generation_cannot_deliver_old_queue():
    db = setup_push()
    a = db.session(A, D)
    first = queued(a)
    db.settings["online"].clear()
    with pytest.raises(BusinessRejected, match="OFFLINE"):
        dispatch(a, first, "first")
    db.settings["online"].add((A, D))
    del db.settings["consent"][A, D]
    with pytest.raises(PermissionError):
        dispatch(a, first, "first")
    db.settings["consent"][A, D] = 2
    with pytest.raises(PermissionError):
        dispatch(a, first, "first")
    row = book(a, Booking(A, R, 1, NOW + timedelta(minutes=30)), "move")
    current = replace(first, consent=2, version=2)
    with pytest.raises(BusinessRejected, match="STALE"):
        dispatch(a, current, "current")
    release(a, row, "release2")
    with pytest.raises(BusinessRejected, match="STALE"):
        dispatch(a, replace(first, consent=2), "late")
    assert dispatch(a, current, "current").received is None
    del db.settings["consent"][A, D]
    with pytest.raises(PermissionError):
        acknowledge(a, current, "ack")
    db.settings["consent"][A, D] = 2
    book(a, Booking(A, R, 2, NOW, cancel=True), "cancel")
    with pytest.raises(BusinessRejected, match="STALE"):
        acknowledge(a, current, "ack")
    assert len([k for k in db.rows if k[1] == "booking-push"]) == 1


def test_offline_retry_after_restart_preserves_original_send_without_a_second_effect():
    db = setup_push()
    cmd = queued(db.session(A, D))
    db.settings["online"].remove((A, D))
    with pytest.raises(BusinessRejected, match="OFFLINE"):
        dispatch(db.session(A, D), cmd, "send")
    assert not any(k[1] == "booking-push" for k in db.rows)
    db.settings["online"].add((A, D))
    sent = dispatch(db.session(A, D), cmd, "send")
    db.now += timedelta(minutes=1)
    assert dispatch(db.session(A, D), cmd, "send") == sent
    assert sent.received is None and sent.sent == NOW
    assert [entry[3] for entry in db.audit if entry[2] == "sim.push.send"] == [
        "OFFLINE",
        "accepted",
    ]
