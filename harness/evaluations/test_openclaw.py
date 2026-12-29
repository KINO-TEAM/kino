"""The KINO host must own the request even if the optional SDK is absent."""

from unittest.mock import patch

from harness.evaluations.aft01_cases import AT, Case, offline, synthetic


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
    with patch("asyncio.create_subprocess_exec", side_effect=FileNotFoundError) as spawn:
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
