"""OPS-01: a synthetic, explicitly ticked scheduler. No app worker is started."""

import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from threading import Barrier, Event
from uuid import uuid4

import pytest

from fixtures.schedule_rehearsal import Approval, Ledger, Slot, Worker

A, B, OWNER, JOB = uuid4(), uuid4(), uuid4(), uuid4()
NOW = datetime(2026, 1, 2, 3, tzinfo=UTC)
SLOT = Slot(A, JOB, NOW)
APPROVED = Approval(SLOT, OWNER, uuid4())


@pytest.fixture(autouse=True)
def no_dispatch(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("no external worker, network or process")

    monkeypatch.setattr(socket, "socket", reject)
    monkeypatch.setattr(subprocess, "Popen", reject)


def test_future_and_unapproved_slots_never_run():
    ledger = Ledger([APPROVED])
    calls = []
    worker = Worker(ledger, lambda slot: calls.append(slot))
    assert worker.tick(SLOT, NOW - timedelta(seconds=1)) is None
    for other in (
        replace(SLOT, store=B),
        replace(SLOT, job=uuid4()),
        replace(SLOT, due=NOW - timedelta(days=1)),
    ):
        assert worker.tick(other, NOW) is None
    assert Worker(Ledger([]), calls.append).tick(SLOT, NOW) is None
    assert calls == [] and ledger.history(A) == ledger.history(B) == ()


@pytest.mark.parametrize(
    "invalid",
    [
        replace(APPROVED, actor=None),
        replace(APPROVED, evidence=None),
        replace(APPROVED, slot=replace(SLOT, due=NOW.replace(tzinfo=None))),
    ],
)
def test_missing_evidence_identity_or_timezone_fails_closed(invalid):
    with pytest.raises(ValueError):
        Ledger([invalid])


def test_restart_uses_shared_result_across_offsets_but_not_stores():
    other = replace(SLOT, store=B)
    second = Approval(other, uuid4(), uuid4())
    ledger = Ledger([APPROVED, second])
    called = []

    def fake(slot):
        called.append(slot)
        return "sample"

    assert called == []
    first = Worker(ledger, fake).tick(SLOT, NOW)
    assert first.approval == APPROVED and first.started == NOW
    assert first.status == "finished" and first.result == "sample"
    local = NOW.astimezone(timezone(timedelta(hours=9)))
    restart = Worker(ledger, fake)
    assert restart.tick(replace(SLOT, due=local), local) == first
    assert ledger.history(B) == ()
    assert restart.tick(other, NOW).approval == second
    assert ledger.history(A) == (first,)
    assert called == [SLOT, other]


def test_conflicting_approvals_and_naive_clock_are_rejected():
    with pytest.raises(ValueError):
        Ledger([APPROVED, replace(APPROVED, actor=uuid4())])
    with pytest.raises(ValueError):
        Worker(Ledger([APPROVED]), lambda slot: "sample").tick(SLOT, NOW.replace(tzinfo=None))


def test_competing_workers_stop_and_drain():
    ledger = Ledger([APPROVED])
    start = Barrier(2, timeout=5)
    entered, release = Event(), Event()
    called = []

    def fake(slot):
        called.append(slot)
        entered.set()
        assert release.wait(5)
        return "sample"

    def attempt():
        start.wait()
        return Worker(ledger, fake).tick(SLOT, NOW)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(attempt) for _ in range(2)]
        try:
            assert entered.wait(3)
            assert ledger.history(A)[0].status == "running"
            assert Worker(ledger, fake).tick(SLOT, NOW).status == "running"
            ledger.stop()
        finally:
            release.set()
        assert "finished" in [f.result().status for f in futures]
    assert called == [SLOT]
    assert ledger.history(A)[0].result == "sample"
    stopped = Ledger([APPROVED])
    stopped.stop()
    assert Worker(stopped, fake).tick(SLOT, NOW) is None
    assert called == [SLOT]


def test_unknown_result_is_not_a_retry_instruction():
    ledger = Ledger([APPROVED])
    calls = []

    def timeout(slot):
        calls.append(slot)
        raise TimeoutError("do not store raw exceptions")

    lost = Worker(ledger, timeout).tick(SLOT, NOW)
    assert lost.status == "unknown" and lost.result is None
    assert Worker(ledger, timeout).tick(SLOT, NOW) == lost
    assert calls == [SLOT] and "exceptions" not in repr(lost)
