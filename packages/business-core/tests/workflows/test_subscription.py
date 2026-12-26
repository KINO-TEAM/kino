from dataclasses import replace
from uuid import UUID

import pytest
from restaurant.workflows.subscription import Session, Subscription, Ticket

A, B, X, Y, ACTOR = (UUID(int=n) for n in range(1, 6))
session = Session(A, ACTOR, 1)
first = Ticket(A, X, 42, "pos", 1, "accepted")
second = Ticket(A, Y, 42, "app", 1, "accepted")


class Socket:
    def __init__(self):
        self.rows = [first, second]
        self.allowed = {session}
        self.callbacks = []
        self.calls = 0
        self.during = None

    def authorized(self, s):
        return s in self.allowed

    def subscribe(self, s, callback):
        self.callbacks.append(callback)
        return lambda: self.callbacks.remove(callback)

    def pages(self, s):
        self.calls += 1
        yield [self.rows[0]]
        if self.during:
            action, self.during = self.during, None
            action()
        yield self.rows[1:]


def test_r1_reverse_duplicates_and_disconnect():
    socket = Socket()
    view = Subscription(socket)

    def interrupt():
        assert view.current() is None
        socket.rows[0] = replace(first, version=3, status="cooking")
        socket.callbacks[0](A, X, 3)

    socket.during = interrupt
    view.connect(session)
    assert view.current() == {X: socket.rows[0], Y: second}
    for v in (2, 3, 1):
        socket.callbacks[0](A, X, v)
    assert socket.calls == 2
    late = socket.callbacks[0]
    view.close()
    socket.rows[0] = replace(first, version=4, status="cancelled")
    late(A, X, 4)
    assert view.current() is None and not socket.callbacks
    view.connect(session)
    assert view.current()[X].status == "cancelled"


def test_isolation_revocation_and_old_session():
    socket = Socket()
    view = Subscription(socket)
    view.connect(session)
    old = socket.callbacks[0]
    old(B, X, 8)
    assert socket.calls == 1
    other = replace(session, epoch=2)
    socket.allowed = {other}
    view.connect(other)
    old(A, X, 9)
    assert socket.calls == 2 and len(socket.callbacks) == 1
    socket.allowed.clear()
    assert view.current() is None and not socket.callbacks
    with pytest.raises(PermissionError):
        view.connect(session)


def test_gap_cannot_claim_success_until_source_catches_up():
    socket = Socket()
    view = Subscription(socket)
    view.connect(session)
    socket.callbacks[0](A, X, 4)
    assert view.current() is None
    socket.rows[0] = replace(first, version=4)
    view.refresh()
    assert view.current()[X].version == 4
    socket.rows[1] = replace(second, store=B)
    with pytest.raises(PermissionError):
        view.refresh()
    assert view.current() is None


def test_authoritative_pages_remove_archived_and_unknown_without_hiding_remaining():
    socket = Socket()
    view = Subscription(socket)
    view.connect(session)
    socket.rows = [first]
    view.refresh()
    assert view.current() == {X: first}
    socket.callbacks[0](A, Y, 5)
    assert view.current() == {X: first}


def test_same_hint_can_recover_after_stale_source_and_foreign_push_disconnects():
    socket = Socket()
    view = Subscription(socket)
    view.connect(session)
    socket.callbacks[0](A, X, 4)
    assert view.current() is None
    socket.rows[0] = replace(first, version=4)
    socket.callbacks[0](A, X, 4)
    assert view.current()[X].version == 4
    socket.rows[1] = replace(second, store=B)
    socket.callbacks[0](A, X, 5)
    assert not socket.callbacks and view.current() is None


def test_failed_subscribe_clears_session():
    socket = Socket()
    view = Subscription(socket)

    def fail(*_):
        raise ConnectionError

    socket.subscribe = fail
    with pytest.raises(ConnectionError):
        view.connect(session)
    assert not view.loading and view.session is None
