from dataclasses import replace
from uuid import UUID

import pytest
from restaurant.workflows import subscription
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


def test_reconnect_cannot_forget_an_unresolved_gap_or_reuse_old_callback():
    socket = Socket()
    view = Subscription(socket)
    view.connect(session)
    previous = socket.callbacks[0]
    previous(A, X, 4)
    assert view.current() is None

    view.connect(session)
    assert view.current() is None
    calls = socket.calls
    previous(A, X, 9)
    socket.callbacks[0](A, X, 3)
    assert socket.calls == calls
    socket.rows[0] = replace(first, version=4, status="cancelled")
    socket.callbacks[0](A, X, 4)
    assert view.current()[X] == socket.rows[0]


def test_failed_initial_scan_detaches_and_does_not_accept_late_hints():
    socket = Socket()
    view = Subscription(socket)

    def interrupt():
        raise ConnectionError("synthetic interruption")

    socket.during = interrupt
    with pytest.raises(ConnectionError):
        view.connect(session)
    assert not socket.callbacks and view.session is None
    assert view.current() is None
    view.connect(session)
    assert view.current() == {X: first, Y: second}


def test_two_devices_confirm_cancellation_and_missed_order_only_after_both_scans():
    a, b = Socket(), Socket()
    pos = Subscription(a, device=UUID(int=6))
    kitchen = Subscription(b, device=UUID(int=7))
    pos.connect(session)
    kitchen.connect(session)
    pos.close()
    kitchen.close()
    cancelled = replace(first, version=3, status="cancelled")
    added = replace(second, order=UUID(int=8))
    a.rows[0] = cancelled

    def add_during_recovery():
        assert pos.current() is None
        a.rows.insert(0, added)  # Behind the first page's cursor.
        a.callbacks[0](A, added.order, added.version)

    a.during = add_during_recovery
    pos.connect(session)
    kitchen.connect(session)
    assert pos.current() == {X: cancelled, Y: second, added.order: added}
    assert not subscription.confirmed_on_both(pos, kitchen, cancelled)
    b.callbacks[0](A, X, 3)
    assert kitchen.current() is None
    assert not subscription.confirmed_on_both(pos, kitchen, cancelled)
    b.rows[0] = cancelled
    b.callbacks[0](A, X, 3)
    assert subscription.confirmed_on_both(pos, kitchen, cancelled)
    assert not subscription.confirmed_on_both(pos, kitchen, added)
    b.rows.append(added)
    kitchen.refresh()
    assert subscription.confirmed_on_both(pos, kitchen, added)
    assert not subscription.confirmed_on_both(pos, kitchen, replace(added, status="cooking"))
    b.allowed.clear()
    assert not subscription.confirmed_on_both(pos, kitchen, added)


@pytest.mark.parametrize("device", [None, UUID(int=6)])
def test_missing_or_repeated_device_cannot_prove_two_reads(device):
    left = Subscription(Socket(), device=device)
    right = Subscription(Socket(), device=device)
    left.connect(session)
    right.connect(session)
    assert not subscription.confirmed_on_both(left, right, first)
    assert not subscription.confirmed_on_both(left, left, first)


def test_only_completed_operations_have_latency_and_stale_hints_do_not_read():
    socket = Socket()
    socket.rows[0] = replace(first, channel="synthetic-private-content", version=2)
    metrics = subscription.LocalMetrics(capacity=2)
    ticks = iter([10, 13, 20, 31, 40, 50, 67])
    view = Subscription(socket, metrics=metrics, clock_ns=ticks.__next__)
    view.connect(session)
    assert list(metrics.latencies_ns) == [("subscribe", 3), ("refresh", 11)]
    notify = socket.callbacks[0]
    notify(A, X, 1)
    notify(A, X, 2)
    notify(B, X, 10)
    assert metrics.stale_hints == 2 and socket.calls == 1
    notify(A, X, 4)
    assert view.current() is None and socket.calls == 3
    assert metrics.failures == {("refresh", "gap"): 1}
    assert list(metrics.latencies_ns) == [("subscribe", 3), ("refresh", 11)]
    socket.rows[0] = replace(first, version=4)
    notify(A, X, 4)
    assert view.current()[X] == socket.rows[0]
    assert list(metrics.latencies_ns) == [("refresh", 11), ("refresh", 17)]
    assert metrics.failures == {("refresh", "gap"): 1}
    view.close()
    notify(A, X, 6)
    assert metrics.stale_hints == 2 and socket.calls == 4


@pytest.mark.parametrize("capacity", [None, 0, -1, True])
def test_metrics_require_a_positive_finite_capacity(capacity):
    with pytest.raises(ValueError):
        subscription.LocalMetrics(capacity)


def test_source_failure_is_not_a_latency_or_a_log_of_order_contents():
    socket = Socket()
    metrics = subscription.LocalMetrics(capacity=1)
    view = Subscription(socket, metrics=metrics)

    def fail(*_):
        raise ConnectionError("synthetic-private-content")

    socket.during = fail
    with pytest.raises(ConnectionError):
        view.connect(session)
    socket.subscribe = fail
    with pytest.raises(ConnectionError):
        view.connect(session)
    assert [name for name, _ in metrics.latencies_ns] == ["subscribe"]
    assert metrics.failures == {("refresh", "error"): 1, ("subscribe", "error"): 1}
    assert not socket.callbacks and view.current() is None


@pytest.mark.parametrize("broken_clock", [False, True])
def test_instrumentation_failure_never_changes_recovery_or_masks_source_error(broken_clock):
    def unavailable(*_):
        raise RuntimeError("collector offline")

    socket = Socket()
    metrics = subscription.LocalMetrics(capacity=1)
    if broken_clock:
        view = Subscription(socket, metrics=metrics, clock_ns=unavailable)
    else:
        metrics.record = unavailable
        view = Subscription(socket, metrics=metrics)
    view.connect(session)
    notify = socket.callbacks[0]
    notify(A, X, 1)
    notify(A, X, 3)
    assert view.current() is None
    socket.rows[0] = replace(first, version=3)
    notify(A, X, 3)
    assert view.current() == {X: socket.rows[0], Y: second}
    socket.rows[0] = replace(first, store=B)
    with pytest.raises(PermissionError):
        view.refresh()
    assert view.current() is None and not socket.callbacks


def test_late_scan_after_store_switch_cannot_record_success_or_restore_old_rows():
    socket = Socket()
    other = replace(session, store=B, epoch=2)
    metrics = subscription.LocalMetrics(capacity=5)
    view = Subscription(socket, metrics=metrics)

    def switch_store():
        socket.allowed = {other}
        socket.rows = [replace(second, store=B)]
        view.connect(other)

    socket.during = switch_store
    view.connect(session)
    assert view.current() == {Y: replace(second, store=B)}
    assert [name for name, _ in metrics.latencies_ns] == ["subscribe", "subscribe", "refresh"]
    assert metrics.failures == {("refresh", "interrupted"): 1}


def test_local_metrics_cannot_retain_arbitrary_labels_or_payloads():
    metrics = subscription.LocalMetrics(capacity=1)
    metrics.record(str(session.store), "error", None)
    metrics.record("refresh", "synthetic-private-content", None)
    metrics.record("refresh", "ok", first)
    assert not metrics.latencies_ns and not metrics.failures
