from contextlib import contextmanager
from uuid import UUID

import pytest
from restaurant.shared.delivery import Delivery, Dispatcher

A, B, EVENT, ACTOR = (UUID(int=n) for n in range(1, 5))


class Queue:
    def __init__(self):
        self.rows = {}
        self.log = []

    @contextmanager
    def commit(self, job):
        pending = self.rows.copy()
        pending.setdefault((job.store, job.event), job)
        yield
        self.rows = pending

    def load(self, store, event):
        return self.rows.get((store, event))

    def swap(self, before, after, actor):
        key = (before.store, before.event)
        if self.rows[key] != before:
            return False
        self.rows[key] = after
        self.log.append((actor, after))
        return True


class Consumer:
    def __init__(self):
        self.effects = []
        self.failure = None

    def applied(self, store, event):
        return (store, event) in self.effects

    def apply_once(self, store, event):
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
