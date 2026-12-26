from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from restaurant.shared import delivery
from restaurant.shared.delivery import Delivery, Dispatcher

A, B, EVENT, ACTOR = (UUID(int=n) for n in range(1, 5))


class Queue:
    def __init__(self):
        self.rows = {}
        self.log = []
        self.on_claim = None
        self.on_finish = None

    @contextmanager
    def commit(self, job):
        pending = self.rows.copy()
        pending.setdefault((job.store, job.event), job)
        yield
        self.rows = pending

    def load(self, store, event):
        return self.rows.get((store, event))

    def swap(self, before, after, actor, *, require_live=False):
        key = (after.store, after.event)
        if before and before.status == "in_flight" and self.on_finish:
            self.on_finish()
        if self.rows.get(key) != before:
            return False
        if require_live and self.clock() >= before.lease_until:
            return False
        self.rows[key] = after
        self.log.append((actor, after))
        if after.status == "in_flight" and self.on_claim:
            self.on_claim()
        return True


class Consumer:
    def __init__(self):
        self.effects = []
        self.failure = None
        self.calls = []
        self.on_apply = None

    def applied(self, store, event):
        return (store, event) in self.effects

    def apply_once(self, store, event):
        self.calls.append((store, event))
        if self.on_apply:
            self.on_apply()
        if self.failure == "before":
            raise ConnectionRefusedError
        if not self.applied(store, event):
            self.effects.append((store, event))
        if self.failure == "after":
            raise TimeoutError


def test_rollback_and_identical_references():
    q, c = Queue(), Consumer()
    worker = Dispatcher(A, q, c)
    with pytest.raises(RuntimeError), q.commit(Delivery(A, EVENT, 2)):
        assert worker.send(EVENT) == "absent"
        raise RuntimeError
    assert worker.send(EVENT) == "absent"
    for store in (B, A, A):
        with q.commit(Delivery(store, EVENT, 2)):
            pass
    assert worker.send(EVENT) == worker.send(EVENT) == "sent"
    assert c.effects == [(A, EVENT)]
    assert Dispatcher(B, q, c).send(EVENT) == "sent"
    assert len(c.effects) == 2
    q.rows[A, EVENT] = q.rows[B, EVENT]
    with pytest.raises(PermissionError):
        worker.send(EVENT)


def test_lost_response_reconciles_after_restart():
    q, c = Queue(), Consumer()
    with q.commit(Delivery(A, EVENT, 1)):
        pass
    c.failure = "after"
    assert Dispatcher(A, q, c).send(EVENT) == "unknown"
    assert Dispatcher(A, q, c).send(EVENT) == "sent"
    assert c.effects == [(A, EVENT)]
    assert q.load(A, EVENT).attempts == 1


def test_inconclusive_lookup_cannot_authorize_another_attempt_even_for_operator():
    class DelayedReceipt(Consumer):
        def applied(self, store, event):
            return None

    q, c = Queue(), DelayedReceipt()
    with q.commit(Delivery(A, EVENT, 3, attempts=1, status="unknown")):
        pass
    dispatcher = Dispatcher(A, q, c, operators=frozenset({ACTOR}))
    assert dispatcher.send(EVENT) == "quarantined"
    assert dispatcher.retry(EVENT, ACTOR) == "quarantined"
    assert q.load(A, EVENT).attempts == 1
    assert c.effects == []


def test_budget_quarantine_and_single_manual_retry():
    q, c = Queue(), Consumer()
    with q.commit(Delivery(A, EVENT, 2)):
        pass
    worker = Dispatcher(A, q, c)
    c.failure = "before"
    assert worker.send(EVENT) == "retry"
    for _ in range(4):
        assert worker.send(EVENT) == "quarantined"
    assert not c.effects and q.load(A, EVENT).attempts == 2
    with pytest.raises(PermissionError):
        worker.retry(EVENT, ACTOR)
    c.failure = None
    admin = Dispatcher(A, q, c, operators=frozenset({ACTOR}))
    assert admin.retry(EVENT, ACTOR) == "sent"
    assert admin.retry(EVENT, ACTOR) == "sent"
    assert c.effects == [(A, EVENT)]
    assert sum(actor == ACTOR for actor, _ in q.log) == 1


NOW = datetime(2026, 12, 20, 18, tzinfo=UTC)
LEASE = timedelta(seconds=5)
ORDER, SECOND, THIRD, OTHER = (UUID(int=n) for n in range(5, 9))


class Replay:
    def __init__(self):
        self.now = NOW
        self.queue, self.consumer = Queue(), Consumer()
        self.events = []
        self.current = None
        self.scope = delivery.Scope(
            "notice",
            "pickup",
            clock=lambda: self.now,
            lease=LEASE,
            history=lambda store, order: [
                e for e in self.events if (e.store, e.aggregate) == (store, order)
            ],
            reminder=lambda store, key: self.current,
        )
        self.queue.clock = self.scope.clock

    def dispatcher(self, store=A, scope=None):
        return Dispatcher(store, self.queue, self.consumer, frozenset({ACTOR}), scope or self.scope)

    def register(self, ref, limit=2, scope=None):
        key = (scope or self.scope).key(ref)
        with self.queue.commit(Delivery(ref.store, key, limit)):
            pass
        return key

    def commit(self, event=EVENT, version=1, *, store=A, order=ORDER, limit=2):
        ref = delivery.Event(store, event, order, version)
        self.events.append(ref)
        self.register(ref, limit)
        return ref


@pytest.mark.parametrize("failure", [None, "before", "after"])
def test_late_result_cannot_finish_its_lease_even_without_a_successor(failure):
    r = Replay()
    first = r.commit()
    key = r.scope.key(first)
    r.consumer.failure = failure

    def during_send():
        r.consumer.on_apply = None
        assert r.dispatcher().send(first) == "busy"
        r.now += LEASE

    r.consumer.on_apply = during_send
    assert r.dispatcher().send(first) == "expired"
    assert r.queue.load(A, key).status == "in_flight"
    assert r.consumer.calls == [(A, key)]
    r.consumer.failure = None
    assert r.dispatcher().send(first) == "sent"
    assert r.queue.load(A, key).attempts == (2 if failure == "before" else 1)
    assert r.consumer.effects == [(A, key)]


@pytest.mark.parametrize("late_refusal", [True, False])
def test_old_response_cannot_overwrite_successor_or_duplicate_its_effect(late_refusal):
    r = Replay()
    first = r.commit()
    key = r.scope.key(first)

    def reclaim():
        r.consumer.on_apply = None
        r.now += LEASE
        assert r.dispatcher().send(first) == "sent"
        if late_refusal:
            raise ConnectionRefusedError

    r.consumer.on_apply = reclaim
    assert r.dispatcher().send(first) == "expired"
    row = r.queue.load(A, key)
    assert (row.status, row.attempts) == ("sent", 2)
    assert r.consumer.effects == [(A, key)]


def test_unavailable_receipt_after_expiry_never_triggers_blind_replay():
    r = Replay()
    first = r.commit()
    key = r.scope.key(first)
    r.consumer.on_apply = lambda: setattr(r, "now", NOW + LEASE)
    assert r.dispatcher().send(first) == "expired"

    def unavailable(store, event):
        raise TimeoutError

    lookup = r.consumer.applied
    r.consumer.applied = unavailable
    assert r.dispatcher().send(first) == "quarantined"
    assert r.dispatcher().retry(first, ACTOR) == "quarantined"
    r.consumer.applied = lookup
    assert r.dispatcher().retry(first, ACTOR) == "sent"
    assert r.consumer.calls == r.consumer.effects == [(A, key)]


def test_lost_ack_after_consumption_and_crash_recovers_even_at_limit():
    r = Replay()
    first = r.commit(limit=1)
    key = r.scope.key(first)

    def crash():
        r.consumer.effects.append((A, key))
        raise RuntimeError("stopped before acknowledgement")

    r.consumer.on_apply = crash
    with pytest.raises(RuntimeError):
        r.dispatcher().send(first)
    r.now += LEASE
    assert r.dispatcher().recover(lambda store, consumer, purpose: [first]) == {first: "sent"}
    assert r.consumer.calls == r.consumer.effects == [(A, key)]
    assert r.queue.load(A, key).attempts == 1


def test_recovery_rechecks_committed_history_and_isolates_a_gap_to_one_order():
    r = Replay()
    first = r.commit()
    third = r.commit(THIRD, 3)
    other = r.commit(OTHER, order=OTHER)
    pending = [third, first, other, third]
    assert r.dispatcher().send(third) == "gap"

    def scan(store, consumer, purpose):
        assert (store, consumer, purpose) == (A, "notice", "pickup")
        return iter(pending)

    assert r.dispatcher().recover(scan) == {first: "sent", other: "sent", third: "gap"}
    assert r.queue.load(A, r.scope.key(third)).attempts == 0
    second = r.commit(SECOND, 2)
    pending.append(second)
    assert r.dispatcher().recover(scan)[third] == "sent"
    assert r.consumer.calls == [(A, r.scope.key(e)) for e in (first, other, second, third)]


def test_uncommitted_and_conflicting_versions_never_reserve_an_attempt():
    r = Replay()
    first = r.commit()
    r.events.clear()
    assert r.dispatcher().send(first) == "gap"
    r.events.extend([first, first])
    conflict = r.commit(SECOND, 1)
    assert r.dispatcher().send(first) == r.dispatcher().send(conflict) == "conflict"
    assert r.queue.log == []
    r.events.remove(conflict)
    assert r.dispatcher().send(first) == "sent"


def test_failed_predecessor_blocks_only_its_own_store_consumer_and_purpose():
    r = Replay()
    first = r.commit(limit=1)
    second = r.commit(SECOND, 2)
    foreign = r.commit(store=B)
    r.consumer.failure = "before"
    assert r.dispatcher().send(first) == "quarantined"
    assert r.dispatcher().send(second) == "blocked"
    r.consumer.failure = None
    with pytest.raises(PermissionError):
        r.dispatcher().send(foreign)
    assert r.dispatcher(B).send(foreign) == "sent"
    for scope in (replace(r.scope, consumer="analytics"), replace(r.scope, purpose="report")):
        r.register(first, scope=scope)
        r.register(second, scope=scope)
        assert r.dispatcher(scope=scope).send(first) == "sent"
        assert r.dispatcher(scope=scope).send(second) == "sent"
    assert r.dispatcher().send(second) == "blocked"
    assert r.dispatcher().retry(first, ACTOR) == r.dispatcher().send(second) == "sent"
    assert len(set(r.consumer.effects)) == 7


@pytest.mark.parametrize("cancel", [True, False])
def test_schedule_change_after_claim_fences_old_dispatch_and_restart(cancel):
    r = Replay()
    old = r.current = delivery.Reminder(A, ORDER, 1, ACTOR, NOW)
    r.register(old)
    new = replace(old, revision=2, due=NOW + LEASE)
    r.queue.on_claim = lambda: setattr(r, "current", None if cancel else new)
    assert r.dispatcher().send(old) == "stale"
    assert r.dispatcher().recover(lambda *_: [old]) == {old: "stale"}
    assert r.consumer.calls == []
    if not cancel:
        r.register(new)
        assert r.dispatcher().send(new) == "early"
        r.now += LEASE
        assert r.dispatcher().send(new) == r.dispatcher().send(new) == "sent"
        assert r.consumer.calls == [(A, r.scope.key(new))]


def test_changed_due_or_recipient_cannot_authorize_manual_resend():
    r = Replay()
    old = r.current = delivery.Reminder(A, ORDER, 1, ACTOR, NOW)
    r.register(old, limit=1)
    r.consumer.failure = "before"
    assert r.dispatcher().send(old) == "quarantined"
    r.consumer.failure = None
    r.current = replace(old, due=NOW - LEASE)
    assert r.dispatcher().retry(old, ACTOR) == "stale"
    r.current = replace(old, recipient=OTHER)
    assert r.dispatcher().retry(old, ACTOR) == "stale"
    assert len(r.consumer.calls) == 1
    r.register(r.current)
    assert r.dispatcher().send(r.current) == "sent"
    assert r.consumer.effects == [(A, r.scope.key(r.current))]


def test_expiry_while_waiting_for_the_result_write_requires_fresh_reconciliation():
    r = Replay()
    first = r.commit()
    r.queue.on_finish = lambda: setattr(r, "now", NOW + LEASE)
    assert r.dispatcher().send(first) == "changed"
    assert r.queue.load(A, r.scope.key(first)).status == "in_flight"
    assert r.dispatcher().send(first) == "sent"
    assert r.consumer.calls == r.consumer.effects == [(A, r.scope.key(first))]


def test_restart_after_commit_can_claim_missing_row_only_with_an_explicit_budget():
    r = Replay()
    first = delivery.Event(A, EVENT, ORDER, 1)
    r.events.append(first)
    key = r.scope.key(first)
    assert r.dispatcher().send(first) == "absent"
    r.consumer.failure = "before"
    scoped = replace(r.scope, limit=1)
    assert r.dispatcher(scope=scoped).recover(lambda *_: [first, first]) == {first: "quarantined"}
    assert r.queue.load(A, key).attempts == 1
    r.consumer.failure = None
    assert r.dispatcher(scope=replace(scoped, limit=5)).send(first) == "quarantined"
    assert r.consumer.calls == [(A, key)]


def test_recovery_rejects_foreign_scan_or_history_before_any_effect():
    r = Replay()
    first = r.commit()
    foreign = r.commit(store=B)
    with pytest.raises(PermissionError):
        r.dispatcher().recover(lambda *_: [first, foreign])
    with pytest.raises(PermissionError):
        r.dispatcher(scope=replace(r.scope, history=lambda *_: [foreign])).send(first)
    assert r.queue.log == r.consumer.calls == []


def test_permanent_refusal_does_not_use_the_remaining_transient_retry_budget():
    r = Replay()
    first = r.commit()

    def reject():
        raise delivery.DeliveryRejected

    r.consumer.on_apply = reject
    assert r.dispatcher().send(first) == r.dispatcher().send(first) == "quarantined"
    assert r.consumer.calls == [(A, r.scope.key(first))]


def test_invalid_persisted_state_never_falls_through_to_send():
    with pytest.raises(ValueError):
        Delivery(A, EVENT, 1, status="unrecognised")
    with pytest.raises(ValueError):
        Delivery(A, EVENT, 1, status="in_flight")
    with pytest.raises(ValueError):
        delivery.Reminder(A, ORDER, 1, ACTOR, NOW.replace(tzinfo=None))
    with pytest.raises(ValueError):
        delivery.Event(A, EVENT, ORDER, True)
    with pytest.raises(ValueError):
        replace(Replay().scope, lease=timedelta(0))


def test_missing_recipient_and_unscoped_event_cannot_bypass_authorized_route():
    r = Replay()
    first = r.commit()
    with pytest.raises(PermissionError):
        r.dispatcher().send(first.event)
    with pytest.raises(ValueError):
        delivery.Reminder(A, ORDER, 1, None, NOW)
    with pytest.raises(ValueError):
        delivery.Event(A, (ORDER, 1, ACTOR), ORDER, 1)
    assert r.queue.log == r.consumer.calls == []


def test_hold_after_claim_does_not_spend_last_attempt_before_dispatch():
    r = Replay()
    first = r.commit(limit=1)
    r.queue.on_claim = r.events.clear
    assert r.dispatcher().send(first) == "gap"
    assert r.queue.load(A, r.scope.key(first)).attempts == 0
    assert r.consumer.calls == []
    r.queue.on_claim = None
    r.events.append(first)
    assert r.dispatcher().send(first) == "sent"


def test_temporary_history_outage_does_not_skip_an_independent_order():
    r = Replay()
    first = r.commit()
    other = r.commit(OTHER, order=OTHER)

    def history(store, order):
        if order == ORDER:
            raise TimeoutError
        return [other]

    runner = r.dispatcher(scope=replace(r.scope, history=history))
    assert runner.recover(lambda *_: [first, other]) == {first: "unavailable", other: "sent"}
    assert r.consumer.calls == [(A, r.scope.key(other))]
    assert r.dispatcher().send(first) == "sent"


def test_timeout_rereading_history_after_claim_restores_live_budget():
    r = Replay()
    first = r.commit(limit=1)
    reads = 0

    def history(store, order):
        nonlocal reads
        reads += 1
        if reads == 2:
            raise TimeoutError
        return [first]

    runner = r.dispatcher(scope=replace(r.scope, history=history))
    assert runner.recover(lambda *_: [first]) == {first: "unavailable"}
    assert r.queue.load(A, r.scope.key(first)).attempts == 0
    assert runner.send(first) == "sent"
    assert len(r.consumer.calls) == 1


def test_manual_claim_interrupted_before_dispatch_preserves_quarantine():
    r = Replay()
    first = r.commit(limit=1)
    r.consumer.failure = "before"
    assert r.dispatcher().send(first) == "quarantined"
    r.consumer.failure = None
    r.queue.on_claim = r.events.clear
    assert r.dispatcher().retry(first, ACTOR) == "gap"
    assert r.queue.load(A, r.scope.key(first)).status == "quarantined"
