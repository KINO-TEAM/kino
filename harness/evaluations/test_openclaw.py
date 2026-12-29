"""The KINO host must own the request even if the optional SDK is absent."""

import asyncio
import json
from unittest.mock import AsyncMock, Mock, patch

import pytest
from agent_runtime.orchestration.openclaw import openclaw

from harness.evaluations.aft01_cases import AT, LATEST, ORDER, Case, offline, synthetic


@offline
async def test_missing_runner_is_unavailable_and_never_switches_engine():
    from agent_runtime.context.snapshot import Limits
    from agent_runtime.orchestration.bootstrap import build

    case = Case()
    app = build(
        case.host,
        synthetic,
        case.clock,
        source=lambda req: case.source,
        limits=Limits(calls=2, turns=4, parallel=2, timeout_ms=100),
    )
    with (
        patch("shutil.which", return_value="node"),
        patch("asyncio.create_subprocess_exec", side_effect=FileNotFoundError) as spawn,
    ):
        result = await app.start("one", "주방 몇 판?", AT)
    assert spawn.call_count == 1
    assert result.reason == "unavailable"
    assert not result.text and not result.calls


@offline
async def test_no_unrequested_interrupt_or_shadow_write():
    from datetime import timedelta

    from agent_runtime.context.snapshot import Limits
    from agent_runtime.orchestration.bootstrap import build
    from agent_runtime.orchestration.proactive import KitchenWatch, Signal

    case = Case()
    app = build(
        case.host,
        synthetic,
        case.clock,
        source=lambda req: case.source,
        limits=Limits(calls=2, turns=4, parallel=2, timeout_ms=100),
    )
    event = Signal(
        session=case.session,
        observed_at=AT,
        busy_since=AT,
        valid_until=AT + timedelta(seconds=10),
        suggestion="extend",
        pizzas=9,
    )
    now = AT
    current = event
    watch = KitchenWatch(app, "one", lambda: current, lambda: now)
    with patch("asyncio.create_subprocess_exec", side_effect=AssertionError) as spawn:
        assert watch.poll() is None
        watch.enabled = True
        now = event.valid_until
        assert watch.poll() is None
        now = AT
        current = None
        assert watch.poll() is None
        current = event.model_copy(update={"session": Case("B").session})
        assert watch.poll() is None
        current = event
        foreground = case.host.begin("one", AT)
        assert watch.poll() is None
        assert case.host.current(foreground)
        spawn.assert_not_called()


def worker(*frames, exit_code=0):
    """Script the SDK side of the private pipe without loading Node."""

    reader = asyncio.StreamReader()
    for frame in frames:
        data = frame if isinstance(frame, bytes) else json.dumps(frame).encode()
        reader.feed_data(data + b"\n")
    reader.feed_eof()
    process = Mock(stdout=reader, returncode=None)
    process.stdin.drain = AsyncMock()
    process.communicate = AsyncMock()
    process.wait = AsyncMock(return_value=exit_code)
    return process


DECIDE = {"type": "decide", "results": []}
SELECT = {"type": "read", "id": "read_1", "name": "get_order", "args": ORDER["arguments"]}
RECENT = {"type": "read", "id": "read_2", "name": "get_latest_order", "args": {}}


@pytest.mark.parametrize(
    "second",
    [
        SELECT,
        dict(RECENT, id="other"),
        dict(RECENT, name="get_order"),
        dict(RECENT, args={"store": "other"}),
        dict(RECENT, args=[]),
    ],
)
@offline
async def test_reject_whole_mismatched_batch_before_any_read(second):
    process = worker(DECIDE, SELECT, second)
    case = Case()
    with (
        patch("shutil.which", return_value="node"),
        patch("asyncio.create_subprocess_exec", return_value=process),
    ):
        result = await case.ask([ORDER, LATEST], "answer", loop=openclaw)
    assert not case.displayed and not result.calls and result.reason == "denied"
    process.kill.assert_called_once()
    process.communicate.assert_awaited_once()


@pytest.mark.parametrize(
    "frames",
    [
        [b"{"],
        [b"X" * 65537],
        [{"type": "read"}],
        [dict(DECIDE, results=[["x", "get_order", "bad"]] * 2)],
        [DECIDE, {"type": "finish", "action": "answer"}],
        [DECIDE, {"type": "finish", "action": "ask"}],
    ],
)
@offline
async def test_bad_reply_or_abnormal_exit_never_displays(frames):
    process = worker(*frames, exit_code=1)
    case = Case()
    with (
        patch("shutil.which", return_value="node"),
        patch("asyncio.create_subprocess_exec", return_value=process),
    ):
        result = await case.ask("ask", loop=openclaw)
    assert not case.displayed and not result.text and not result.calls
    assert result.reason in {"denied", "unavailable"}


@offline
async def test_watchdog_reaps_silent_runner():
    process = worker()
    process.stdout = asyncio.StreamReader()
    case = Case()
    with (
        patch("shutil.which", return_value="node"),
        patch("asyncio.create_subprocess_exec", return_value=process),
        patch("agent_runtime.orchestration.openclaw.WATCHDOG_SECONDS", 0.03),
    ):
        result = await case.ask("ask", loop=openclaw)
    assert result.reason == "unavailable" and not case.displayed
    process.kill.assert_called_once()
    process.communicate.assert_awaited_once()


@offline
async def test_pipe_parallel_success_correlates_reversed_reads():
    from harness.evaluations.test_aft01_async import Gate, gated

    case = Case()
    first, second = Gate(), Gate()
    finished = []
    registry = gated(case, {"get_order": first, "get_latest_order": second}, [], finished)
    process = worker()
    process.stdout = asyncio.StreamReader()
    replies = []
    names = {frame["id"]: frame["name"] for frame in (SELECT, RECENT)}

    def receive_from_host(line):
        message = json.loads(line)
        if isinstance(message, list):
            frames = [SELECT, RECENT]
        elif message == "answer":
            frames = [{"type": "finish", "action": "answer"}]
        elif "tools" in message:
            frames = [DECIDE]
        else:
            key = message["id"]
            replies.append([key, names[key], message["value"]])
            if len(replies) != 2:
                return
            frames = [dict(DECIDE, results=replies[::-1])]
        for frame in frames:
            process.stdout.feed_data(json.dumps(frame).encode() + b"\n")

    process.stdin.write.side_effect = receive_from_host
    with (
        patch("shutil.which", return_value="node"),
        patch("asyncio.create_subprocess_exec", return_value=process),
    ):
        task = case.ask(
            [ORDER, LATEST],
            "answer",
            question="선택과 방금 접수 비교",
            loop=openclaw,
            registry=registry,
        )
        await asyncio.gather(first.entered.wait(), second.entered.wait())
        second.release.set()
        await second.finished.wait()
        first.release.set()
        result = await task
    assert finished == ["get_latest_order", "get_order"]
    assert result.reason == "answer" and result.calls == 2
    assert result.text.index("A41") < result.text.index("A42")


@offline
async def test_pipe_clarifies_without_lookup():
    process = worker(DECIDE, {"type": "finish", "action": "ask"})
    case = Case()
    with (
        patch("shutil.which", return_value="node"),
        patch("asyncio.create_subprocess_exec", return_value=process),
    ):
        result = await case.ask("ask", question="7번 주문", loop=openclaw)
    assert result.reason == "clarify" and result.calls == 0
    assert result.text == "어느 영업일의 주문인가요?"


@pytest.mark.parametrize("expire", [True, False])
@offline
async def test_pipe_kills_worker_on_session_loss_or_deadline(expire):
    process = worker()
    process.stdout = asyncio.StreamReader()
    waiting = asyncio.Event()
    process.stdin.drain.side_effect = waiting.set
    case = Case()
    with (
        patch("shutil.which", return_value="node"),
        patch("asyncio.create_subprocess_exec", return_value=process),
    ):
        task = case.ask([ORDER], "answer", loop=openclaw)
        await waiting.wait()
        if expire:
            case.clock.advance(100)
        else:
            case.host.set("one", Case("B").session)
        result = await task
    assert not result.text and not case.displayed and not result.calls
    assert result.reason == ("timeout" if expire else "cancelled")
    process.kill.assert_called_once()
    process.communicate.assert_awaited_once()


@offline
async def test_deadline_during_cleanup_still_drains_pipes():
    case = Case()
    process = worker(b"{")
    draining = asyncio.Event()
    release = asyncio.Event()
    completed = asyncio.Event()

    async def drain():
        draining.set()
        await release.wait()
        completed.set()

    process.communicate.side_effect = drain
    with (
        patch("shutil.which", return_value="node"),
        patch("asyncio.create_subprocess_exec", return_value=process),
    ):
        task = case.ask("ask", loop=openclaw)
        await draining.wait()
        case.clock.advance(100)
        await asyncio.sleep(0)
        release.set()
        result = await task
    assert completed.is_set() and result.reason == "timeout"
    process.kill.assert_called_once()
