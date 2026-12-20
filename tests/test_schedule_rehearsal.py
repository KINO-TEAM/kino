"""OPS-01: a synthetic, explicitly ticked scheduler. No app worker is started."""

import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from threading import Barrier, Event
from uuid import UUID

import pytest

from fixtures.schedule_rehearsal import Approval, Ledger, Slot, Worker

A, B, OWNER, JOB = UUID(int=1), UUID(int=2), UUID(int=3), UUID(int=4)
NOW = datetime(2026, 1, 2, 3, tzinfo=UTC)
SLOT = Slot(A, JOB, NOW)
APPROVED = Approval(SLOT, OWNER, UUID(int=5))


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
        replace(SLOT, job=UUID(int=6)),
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
    second = Approval(other, UUID(int=7), UUID(int=8))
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
        Ledger([APPROVED, replace(APPROVED, actor=UUID(int=9))])
    with pytest.raises(ValueError):
        Worker(Ledger([APPROVED]), lambda slot: "sample").tick(SLOT, NOW.replace(tzinfo=None))


def test_stop_blocks_new_slots_and_preserves_in_flight_result():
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
        outcomes = {f.result().status for f in futures}
        assert "finished" in outcomes <= {"finished", "running"}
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
    assert calls == [SLOT] and "do not store raw exceptions" not in repr(lost)


@pytest.mark.parametrize(
    ("response", "error"), [(None, RuntimeError), ("", ValueError), (42, ValueError)]
)
def test_unexpected_failure_keeps_reservation_after_worker_replacement(response, error):
    ledger = Ledger([APPROVED])
    calls = []

    def fake(slot):
        calls.append(slot)
        if response is None:
            raise RuntimeError("synthetic failure")
        return response

    with pytest.raises(error):
        Worker(ledger, fake).tick(SLOT, NOW)
    [record] = ledger.history(A)
    assert record.status == "unknown" and record.result is None
    assert Worker(ledger, fake).tick(SLOT, NOW) == record
    assert calls == [SLOT]
