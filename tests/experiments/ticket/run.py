"""TICKET-01. Synthetic orders, fake seconds since 18:00 and a disposable PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from multiprocessing import get_context
from threading import Barrier
from uuid import uuid4

from tests.experiments.db.run import cancellation, isolated

from .ledger import Ledger


def verify_restart(db, order, expected):
    assert db.read(order) == expected


def restart(db, order, expected):
    # A cold interpreter receives the restricted application connection settings only.
    child = get_context("spawn").Process(target=verify_restart, args=(db, order, expected))
    child.start()
    try:
        child.join(timeout=12)
        assert child.exitcode == 0
    finally:
        if child.is_alive():
            child.kill()
            child.join()
        child.close()


def cases(db):
    order = db.new()
    db.bake(order)
    original = db.apply(order, "extend", 300, seconds=120, key="plus", version=3, generation=1)
    assert original.due == 480
    assert (
        db.apply(order, "extend", 305, seconds=120, key="plus", version=3, generation=1) == original
    )
    assert db.apply(order, "extend", 305, seconds=60, key="plus", version=3, generation=1) == "KEY"
    assert (
        db.apply(order, "extend", 305, seconds=120, key="other", version=3, generation=1)
        == "GENERATION"
    )
    assert db.apply(order, "timer", 360, generation=1) == "GENERATION"
    assert db.apply(order, "timer", 360) == "INVALID_TRANSITION"
    restart(db, order, (1, 4, 2, None, 0, "idle", 0))
    assert db.apply(order, "staff", 420).actual == 420
    assert db.apply(order, "timer", 480, generation=2) == "GENERATION"
    assert db.read(order) == (1, 5, 3, 420, 1, "sent", 1)
    db.check_isolation(order)
    restart(db, order, (1, 5, 3, 420, 1, "sent", 1))
    print("K1 extension, key replay, superseded timers, staff at 420")

    order = db.new()
    db.bake(order)
    db.apply(order, "timer", 360)
    restart(db, order, (1, 4, 1, None, 1, "sent", 1))
    assert db.apply(order, "staff", 420).actual == 420
    assert db.apply(order, "staff", 421) == "INVALID_TRANSITION"
    assert db.read(order) == (1, 5, 2, 420, 1, "sent", 1)
    print("K2 no invented measurement, no second notice")

    order = db.new()
    db.bake(order)
    assert db.apply(order, "timer", 360, revision=2) == "REVISION"
    db.apply(order, "timer", 360, outcome="failed")
    assert db.apply(order, "retry", 360) == "INVALID_TRANSITION"
    for now in (361, 363, 367):
        db.apply(order, "retry", now, outcome="failed")
    assert db.apply(order, "retry", 400) == "INVALID_TRANSITION"
    assert db.read(order) == (1, 7, 1, None, 4, "manual", 1)
    for check, notice in (("confirmed", "sent"), ("unavailable", "manual")):
        order = db.new()
        db.bake(order)
        db.apply(order, "timer", 360, outcome="lost")
        assert db.apply(order, "retry", 365) == "INVALID_TRANSITION"
        db.apply(order, check, 370)
        assert db.read(order) == (1, 5, 1, None, 1, notice, 1)
    order = db.new()
    db.bake(order)
    assert db.apply(order, "staff", 330, outcome="failed").actual == 330
    assert db.apply(order, "retry", 331).notice == "sent"
    assert db.read(order) == (1, 5, 2, 330, 2, "sent", 1)
    order = db.new()
    db.bake(order)
    db.apply(order, "timer", 360, outcome="failed")
    assert db.apply(order, "retry", 361, version=3, route="agency") == "STALE"
    assert db.apply(order, "retry", 360, route="agency") == "INVALID_TRANSITION"
    assert db.apply(order, "retry", 361).notice == "sent"
    assert db.apply(order, "timer", 362, route="agency") == "INVALID_TRANSITION"
    assert db.read(order) == (1, 5, 1, None, 2, "sent", 1)
    order = db.new()
    db.bake(order)
    db.apply(order, "timer", 360, outcome="failed")
    assert db.apply(order, "retry", 361, route="agency") == "ROUTE_REVIEW"
    assert db.read(order) == (1, 4, 1, None, 1, "retry", 1)
    assert db.apply(order, "retry", 362) == "ROUTE_REVIEW"
    assert db.apply(order, "staff", 363).actual == 363
    assert db.read(order)[4:] == (1, "retry", 1)
    print("K3 attempts capped, lost acknowledgment, manual review on route change")

    order = db.new(pizzas=0)
    db.apply(order, "start", 20)
    assert db.apply(order, "insert", 21) == "INVALID_TRANSITION"
    assert db.apply(order, "staff", 19) == "STALE"
    assert db.apply(order, "staff", 30, version=1) == "STALE"
    assert db.apply(order, "staff", 30).actual == 30
    assert db.read(order) == (1, 3, 1, 30, 1, "sent", 1)
    cancelled = db.new()
    assert db.apply(cancelled, "cancel", 5).state == "cancelled"
    assert db.apply(cancelled, "start", 6) == "INVALID_TRANSITION"
    assert db.read(cancelled) == (1, 2, 1, None, 0, "idle", 0)
    for reason in ("revise", "cancel"):
        order = db.new()
        db.bake(order)
        db.retire(order, reason)
        assert db.apply(order, "timer", 360, revision=1, generation=1) == "RETIRED"
        assert db.read(order) == (1 + int(reason == "revise"), 3, 2, None, 0, "idle", 0)
    print("No pizza, stale revision/time, cancellation and retirement")


def races(db):
    for names in (("timer", "timer"), ("staff", "timer"), ("timer", "staff")):
        order = db.new()
        db.bake(order)
        gate = Barrier(2, timeout=10)

        def send(name, order=order, gate=gate):
            return db.apply(order, name, 360, generation=1, version=3, gate=gate)

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(send, names))
        assert sum(isinstance(x, str) for x in outcomes) == 1
        assert all(x in ("STALE", "GENERATION") for x in outcomes if isinstance(x, str))
        snapshot = db.read(order)
        assert snapshot[4:] == (1, "sent", 1)
        if "staff" in names:
            if snapshot[3] is None:
                # The timer won. Replay the explicit staff action after refreshing the ticket.
                db.apply(order, "staff", 360)
            assert db.read(order)[3:] == (360, 1, "sent", 1)
        else:
            assert snapshot[3] is None
    print("K2 separate connections: timer/timer and staff/timer")


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    with cancellation() as pending, isolated(pending) as settings:
        db = Ledger(settings, pending, uuid4())
        cases(db)
        races(db)
        print("Matched transitions including refusals:", db.compared)


if __name__ == "__main__":
    main()
