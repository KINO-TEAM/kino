from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Lock
from uuid import UUID

import pytest
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.ticket import Action, Board

A, B, ORDER, USER = (UUID(int=n) for n in range(1, 5))


class Memory:
    def __init__(self):
        self.rows = {}
        self.events = []
        self.keys = {}
        self.now = 0
        self.lock = Lock()
        self.outcome = "ok"

    @contextmanager
    def transaction(self):
        with self.lock:
            before = self.rows.copy(), self.events.copy(), self.keys.copy()
            try:
                yield self
            except Exception:
                self.rows, self.events, self.keys = before
                raise

    def allowed(self, store, actor, action):
        return actor == USER

    def prior(self, scope):
        return self.keys.get(scope)

    def load(self, store, order):
        return self.rows.get((store, order))

    def record(self, scope, action, result):
        self.keys[scope] = (action, result)
        if result:
            self.events.append((scope, action, result))
            self.rows[result.store, result.order] = result

    def perform(self, action, version, key=None, seconds=0, store=A, source=None):
        board = Board(store, USER, self)
        return board.run(
            Action(source or store, ORDER, version, action, seconds), key=key or action
        )

    def insert(self):
        self.perform("accept", 0)
        self.perform("start", 1)
        return self.perform("insert", 2)


def test_store_and_cancel_race():
    db = Memory()
    with pytest.raises(PermissionError):
        db.perform("accept", 0, source=B)
    db.perform("accept", 0, store=B)
    db.perform("accept", 0)

    def compete(name):
        try:
            return db.perform(name, 1).version
        except BusinessRejected as exc:
            return exc.code

    with ThreadPoolExecutor(2) as pool:
        assert set(pool.map(compete, ["cancel", "start"])) == {2, "STALE"}
    assert db.rows[B, ORDER].version == 1 and len(db.rows) == 2


def test_k1_extension_replay_stale_and_staff():
    db = Memory()
    assert db.insert().due == 360
    db.now = 300
    extended = db.perform("extend", 3, seconds=120)
    assert extended.due == 480
    with pytest.raises(KeyReused):
        db.perform("extend", 3, seconds=60)
    with pytest.raises(BusinessRejected, match="STALE"):
        db.perform("extend", 3, "other", 120)
    db.now = 360
    with pytest.raises(BusinessRejected, match="STALE"):
        db.perform("timer", 3)
    db.now = 420
    result = db.perform("staff", 4)
    assert result.actual == 420 and result.attempts == 1
    db.now = 480
    assert db.perform("extend", 3, seconds=120) == extended
    with pytest.raises(BusinessRejected):
        db.perform("timer", 4, "late")
    assert db.rows[A, ORDER] == result


@pytest.mark.parametrize(
    "outcome,expected", [("ok", "sent"), ("lost", "unknown"), ("failed", "retry")]
)
def test_k2_k3_timer_never_creates_measurement_or_rearms_final_failure(outcome, expected):
    db = Memory()
    db.outcome = outcome
    db.insert()
    db.now = 360
    row = db.perform("timer", 3)
    assert row.actual is None and row.notice == expected
    if outcome == "failed":
        for attempt in range(3):
            db.now += 10
            row = db.perform("retry", row.version, str(attempt))
        assert row.notice == "manual" and row.attempts == 4
    if outcome == "lost":
        row = db.perform("confirmed", row.version)
        assert row.notice == "sent" and row.attempts == 1
    db.now = 420
    done = db.perform("staff", row.version)
    assert done.actual == 420 and done.attempts == row.attempts and done.notice == row.notice


def test_no_replay_after_unknown_or_racing_staff():
    db = Memory()
    db.insert()
    db.outcome = "lost"
    db.now = 360
    unknown = db.perform("timer", 3)
    held = db.perform("unavailable", unknown.version)
    assert held.notice == "manual"
    with pytest.raises(BusinessRejected, match="INVALID_TRANSITION"):
        db.perform("cancel", held.version)

    def press(key):
        try:
            return db.perform("staff", held.version, key).actual
        except BusinessRejected as exc:
            return exc.code

    with ThreadPoolExecutor(2) as pool:
        assert set(pool.map(press, ["staff1", "staff2"])) == {360, "STALE"}
    assert db.rows[A, ORDER].attempts == 1


def test_staff_waits_for_pizza_insertion_and_notifies_once():
    db = Memory()
    db.perform("accept", 0)
    cooking = db.perform("start", 1)
    db.now = 60
    with pytest.raises(BusinessRejected, match="INVALID_TRANSITION"):
        db.perform("staff", 2, "early")
    assert db.rows[A, ORDER] == cooking
    assert cooking.actual is None and cooking.attempts == 0
    assert db.perform("insert", 2).due == 420
    result = db.perform("staff", 3)
    assert result.actual == 60 and result.attempts == 1
    db.now = 420
    assert db.perform("staff", 3) == result
    with pytest.raises(BusinessRejected, match="INVALID_TRANSITION"):
        db.perform("timer", 4)


def test_only_explicit_non_pizza_acceptance_can_skip_oven():
    db = Memory()
    counts = {(A, ORDER): 0, (B, ORDER): 2}
    db.pizza_count = lambda store, order: counts[store, order]
    for store in (A, B):
        db.perform("accept", 0, store=store)
        db.perform("start", 1, store=store)
    counts[A, ORDER], counts[B, ORDER] = 2, 0
    db.now = 360
    for action in ("insert", "timer", "extend"):
        with pytest.raises(BusinessRejected, match="INVALID_TRANSITION"):
            db.perform(action, 2)
    with pytest.raises(BusinessRejected, match="INVALID_TRANSITION"):
        db.perform("staff", 2, store=B)
    result = db.perform("staff", 2)
    assert result.actual == 360 and result.due is None and result.attempts == 1
    assert db.perform("staff", 2) == result
    assert db.rows[B, ORDER].attempts == 0


@pytest.mark.parametrize("count", [False, -1, 0.0, "0", None])
def test_invalid_count_does_not_enable_non_pizza_completion(count):
    db = Memory()
    db.pizza_count = lambda store, order: count
    with pytest.raises(BusinessRejected, match="INVALID_PIZZA_COUNT"):
        db.perform("accept", 0)
    assert not db.rows and not db.events
