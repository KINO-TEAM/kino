"""Explicit SDK integration tests. Run with pytest on this file after npm ci."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import pytest
from agent_runtime.context.snapshot import Limits
from agent_runtime.orchestration.bootstrap import build
from agent_runtime.orchestration.openclaw import openclaw
from agent_runtime.orchestration.proactive import KitchenWatch, Signal
from restaurant.workflows.operation_pressure import PRESSURE_MAX_GAP, pressure

from harness.evaluations.aft01_cases import AT, LATEST, ORDER, Case, offline, synthetic
from harness.evaluations.test_aft01_async import Gate, gated


@offline
async def test_parallel_sdk_calls_keep_their_identity():
    case = Case()
    first, second = Gate(), Gate()
    started, finished = [], []
    registry = gated(case, {"get_order": first, "get_latest_order": second}, started, finished)
    task = case.ask(
        [ORDER, LATEST],
        "answer",
        question="선택과 방금 접수 비교",
        registry=registry,
        loop=openclaw,
    )
    await asyncio.gather(first.entered.wait(), second.entered.wait())
    second.release.set()
    await second.finished.wait()
    first.release.set()
    result = await task
    assert finished == ["get_latest_order", "get_order"]
    assert result.calls == 2 and result.text.index("A41") < result.text.index("A42")


def monitor(case, current, now, registry=None):
    app = build(
        case.host,
        synthetic,
        case.clock,
        source=lambda req: case.source,
        limits=Limits(calls=2, turns=4, parallel=2, timeout_ms=100),
        registry=registry,
    )
    return KitchenWatch(app, "one", current, now, enabled=True)


def signal(case, minutes=0):
    prior = (AT - timedelta(seconds=5), AT - timedelta(minutes=minutes)) if minutes else None
    sample = pressure(AT, PRESSURE_MAX_GAP, prior, 6, 2, 1, None)
    return Signal(
        session=case.session,
        observed_at=sample.observed_at,
        valid_until=sample.valid_until,
        busy_since=sample.continuity[1],
        suggestion=sample.suggest(AT, enabled=True, rejected=False),
        pizzas=9,
    )


@pytest.mark.parametrize("minutes, advice", [(0, "조리시간 연장"), (10, "일시중지")])
@offline
async def test_event_rechecks_snapshot_then_suggests_once(minutes, advice):
    case = Case()
    event = signal(case, minutes)
    watch = monitor(case, lambda: event, lambda: AT)
    result = await watch.poll()
    assert result.reason == "answer" and result.calls == 1
    assert advice in result.text and "9판" in result.text
    assert case.displayed == [result]
    assert watch.poll() is None


@pytest.mark.parametrize(
    "change", ["expire", "disable", "disconnect", "different_count", "partial", "logout"]
)
@offline
async def test_changed_evidence_is_silent(change):
    case = Case()
    gate = Gate()
    event, now = signal(case), AT
    if change == "different_count":
        event = event.model_copy(update={"pizzas": 8})
    if change == "partial":
        case.source = replace(case.source, complete=False)
    registry = gated(case, {"get_kitchen_load": gate}, [], [])
    watch = monitor(case, lambda: event, lambda: now, registry)
    task = watch.poll()
    await gate.entered.wait()
    if change == "expire":
        now = event.valid_until
    if change == "disable":
        watch.enabled = False
    if change == "disconnect":
        event = None
    if change == "logout":
        case.host.close("one")
    gate.release.set()
    result = await task
    assert not result.text and not case.displayed


@offline
async def test_failed_display_does_not_suppress_retry():
    case = Case()
    attempts = []

    def display(outcome):
        attempts.append(outcome)
        if len(attempts) == 1:
            raise RuntimeError("display interrupted")

    from agent_runtime.adapters.screen import ScreenHost

    case.host = ScreenHost(display)
    case.host.set("one", case.session)
    watch = monitor(case, lambda: signal(case), lambda: AT)
    assert (await watch.poll()).reason == "unavailable"
    assert (await watch.poll()).reason == "answer"
    assert len(attempts) == 2
    assert watch.poll() is None


@offline
async def test_lost_host_source_is_silent():
    case = Case()

    def disconnected():
        raise ConnectionError("disconnected")

    watch = monitor(case, disconnected, lambda: AT)
    assert watch.poll() is None
    assert not case.displayed


@pytest.mark.parametrize("during_display", [False, True])
@offline
async def test_session_loss_in_signal_callback_stays_silent(during_display):
    case = Case()
    events = [signal(case)] if during_display else []

    def current():
        if events:
            return events.pop()
        raise KeyError("session no longer available")

    watch = monitor(case, current, lambda: AT)
    task = watch.poll()
    if during_display:
        assert (await task).reason == "cancelled"
    else:
        assert task is None
    assert not case.displayed


@offline
async def test_failing_before_display_callback_never_publishes():
    case = Case()

    def failed(run, result):
        raise RuntimeError("private")

    app = replace(monitor(case, lambda: None, lambda: AT).app, before_display=failed)
    outcome = await app.start("one", "주방 몇 판?", AT)
    assert outcome.reason == "unavailable"
    assert not outcome.text and not case.displayed and "private" not in repr(outcome)
