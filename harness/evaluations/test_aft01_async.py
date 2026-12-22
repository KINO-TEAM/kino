"""Deterministic interleavings. No wall-clock sleeps."""

import asyncio
from dataclasses import replace

import pytest

from harness.evaluations.aft01_cases import AT, LATEST, LOAD, ORDER, Case, offline


class Gate:
    def __init__(self):
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.cancelled = asyncio.Event()
        self.finished = asyncio.Event()

    async def pause(self):
        self.entered.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            await self.release.wait()  # uncooperative until acknowledged
        finally:
            self.finished.set()


def gated(case, gates, started, finished):
    from agent_runtime.adapters.reads import read_registry
    from agent_runtime.tools.registry import ToolRegistry

    def factory(req):
        def wrap(tool):
            async def handle(scope, args):
                started.append(tool.name)
                if tool.name in gates:
                    await gates[tool.name].pause()
                result = await tool.handler(scope, args)
                finished.append(tool.name)
                return result

            return replace(tool, handler=handle)

        return ToolRegistry([wrap(t) for t in read_registry(req, case.source).items])

    return factory


@offline
async def test_host_processes_c_while_waiting_for_a_and_b_reversed():
    c = Case()
    first, second = Gate(), Gate()
    started, finished = [], []
    reg = gated(c, {"get_order": first, "get_latest_order": second}, started, finished)
    task = c.ask([ORDER, LATEST], "answer", registry=reg, question="선택과 방금 접수 비교")
    await first.entered.wait()
    await second.entered.wait()
    incoming = replace(c.b, target=replace(c.b.target, alias="A43"), accepted_at=AT)
    c.source = replace(c.source, orders=(*c.source.orders, incoming))
    assert not task.done()
    second.release.set()
    await second.finished.wait()
    first.release.set()
    r = await task
    assert finished == ["get_latest_order", "get_order"]
    assert r.calls == 2 and r.reason == "answer" and r.text.index("A41") < r.text.index("A42")
    assert "A43" not in r.text
    assert [e.source for e in c.prompts[-1].evidence] == ["get_order", "get_latest_order"]


@pytest.mark.parametrize(
    "event",
    ["cancel", "expire", "revoke", "switch", "target", "replace", "store", "actor", "device"],
)
@offline
async def test_late_result_is_discarded_without_disturbing_other_window(event):
    from agent_runtime.context.snapshot import Limits

    c = Case()
    gate = Gate()
    started = []
    task = c.ask(
        [ORDER, LOAD],
        "answer",
        registry=gated(c, {"get_order": gate}, started, []),
        limits=Limits(calls=2, turns=4, parallel=1, timeout_ms=100),
    )
    await gate.entered.wait()
    if event == "cancel":
        c.host.cancel("one")
    elif event == "expire":
        c.clock.advance(100)
    elif event == "replace":
        newer = c.ask([LATEST], "answer")
    else:
        field = {
            "revoke": {"permissions": frozenset()},
            "switch": {"epoch": 8},
            "target": {"selected": None},
            "store": {"store": "B"},
            "actor": {"actor": "next"},
            "device": {"device": "other"},
        }[event]
        c.host.set("one", c.session.model_copy(update=field))
    await gate.cancelled.wait()
    other = await c.ask([LOAD], "answer", window="two")
    assert other.reason == "answer"
    if event == "replace":
        assert (await newer).reason == "answer"
    gate.release.set()
    r = await task
    assert r.reason == ("timeout" if event == "expire" else "cancelled")
    assert started == ["get_order"] and r.calls == 1 and gate.finished.is_set()
    assert all(f.source != "get_order" for p in c.prompts for f in p.evidence)
    assert len(c.displayed) == (2 if event == "replace" else 1) and not r.text


@offline
async def test_deadline_spans_provider_model_and_tool():
    from agent_runtime.adapters.screen import ScreenContextProvider

    c = Case()
    gate = Gate()

    class Delayed(ScreenContextProvider):
        async def collect(self, request):
            c.clock.advance(40)
            return await super().collect(request)

    async def propose(prompt):
        c.clock.advance(35)
        return [LOAD]

    task = c.ask(
        propose, "answer", provider=Delayed(), registry=gated(c, {"get_kitchen_load": gate}, [], [])
    )
    await gate.entered.wait()
    c.clock.advance(25)
    await gate.cancelled.wait()
    gate.release.set()
    assert (await task).reason == "timeout" and len(c.prompts) == 1 and not c.displayed


@pytest.mark.parametrize("stage", ["provider", "model", "retry", "display"])
@offline
async def test_timeout_has_no_extra_budget_or_late_output(stage):
    from agent_runtime.adapters.screen import ScreenContextProvider

    c = Case()

    class Delayed(ScreenContextProvider):
        async def collect(self, request):
            if stage == "provider":
                c.clock.advance(100)
            return await super().collect(request)

    async def expire(prompt):
        c.clock.advance(100)
        return "answer" if stage == "display" else [ORDER]

    steps = ([LOAD], expire) if stage in ("display", "retry") else (expire,)
    r = await c.ask(*steps, provider=Delayed())
    assert r.reason == "timeout" and not r.text and not c.displayed
    assert r.calls == int(stage in ("retry", "display"))
    if stage == "provider":
        assert not c.prompts


@pytest.mark.parametrize("mode", ["failure", "late", "missing", "injected"])
@offline
async def test_context_boundary(mode):
    from agent_runtime.adapters.screen import ScreenContextProvider

    c = Case()

    class Provider(ScreenContextProvider):
        async def collect(self, req):
            if mode == "failure":
                raise RuntimeError("private")
            hint = await super().collect(req)
            if mode == "late":
                return hint.model_copy(update={"as_of": AT.replace(hour=22)})
            if mode == "injected":
                return hint.model_copy(
                    update={"selected": hint.selected.model_copy(update={"alias": "B41"})}
                )
            return hint.model_copy(update={"selected": None, "completeness": "partial"})

    r = await c.ask([ORDER], "answer", provider=Provider())
    assert not r.calls and "private" not in repr(r)
    if mode == "missing":
        assert r.reason == "clarify" and not c.prompts[0].selected
    else:
        assert r.reason == ("unavailable" if mode == "failure" else "denied")
        assert not c.prompts


@pytest.mark.parametrize("steps", [([ORDER, LOAD], [LATEST]), ([ORDER], [ORDER], [ORDER])])
@offline
async def test_attempt_three_never_runs(steps):
    c = Case()
    started = []
    r = await c.ask(*steps, registry=gated(c, {}, started, []))
    assert r.reason == "call_limit" and r.calls == len(started) == 2 and r.proposals == 3
    assert not c.displayed


@offline
async def test_turn_limit_separate_from_call_limit():
    from agent_runtime.context.snapshot import Limits

    c = Case()
    r = await c.ask([ORDER], "answer", limits=Limits(calls=2, turns=1, parallel=1, timeout_ms=100))
    assert r.reason == "turn_limit" and len(c.prompts) == 1 and r.calls == 1


@offline
async def test_failure_does_not_mean_zero():
    from agent_runtime.adapters.reads import read_registry
    from agent_runtime.tools.registry import ToolRegistry

    c = Case()

    async def fail(scope, args):
        raise RuntimeError("private")

    def registry(req):
        return ToolRegistry([replace(t, handler=fail) for t in read_registry(req, c.source).items])

    r = await c.ask([LOAD], "answer", registry=registry)
    assert r.reason == "unavailable" and not r.text and "private" not in repr(r)


@offline
async def test_caller_cancel_cannot_restart_model():
    c = Case()
    gate = Gate()

    async def delayed(prompt):
        await gate.pause()
        return [ORDER]

    started = []
    task = c.ask(delayed, "answer", registry=gated(c, {}, started, []))
    await gate.entered.wait()
    task.cancel()
    await gate.cancelled.wait()
    gate.release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not started and not c.displayed and len(c.prompts) == 1


@offline
async def test_failed_parallel_read_drains_sibling():
    from agent_runtime.adapters.reads import read_registry
    from agent_runtime.tools.registry import ToolRegistry

    c = Case()
    started = asyncio.Event()
    drained = asyncio.Event()

    async def blocked(scope, args):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            drained.set()

    async def fail(scope, args):
        await started.wait()
        raise RuntimeError("private")

    def registry(req):
        return ToolRegistry(
            [
                replace(t, handler=blocked if t.name == "get_order" else fail)
                for t in read_registry(req, c.source).items
            ]
        )

    r = await c.ask([ORDER, LOAD], "answer", registry=registry)
    assert r.reason == "unavailable" and r.calls == 2
    assert drained.is_set() and not c.displayed and len(c.prompts) == 1


@offline
async def test_display_routes_to_original_window_and_generation():
    c = Case()
    gate = Gate()
    first = c.ask([ORDER], "answer", registry=gated(c, {"get_order": gate}, [], []))
    await gate.entered.wait()
    other = await c.ask([LATEST], "answer", window="two")
    gate.release.set()
    old = await first
    newer = await c.ask([LOAD], "answer")
    assert c.displayed == [other, old, newer]
    assert [r.window for r in c.displayed] == ["two", "one", "one"]
    assert 0 < old.serial < other.serial < newer.serial
    assert "A42" in other.text and "A41" in old.text and "9판" in newer.text


@offline
async def test_close_invalidates_running_request_and_forgets_session():
    c = Case()
    gate = Gate()
    task = c.ask([ORDER], "answer", registry=gated(c, {"get_order": gate}, [], []))
    await gate.entered.wait()
    try:
        c.host.close("one")
        await gate.cancelled.wait()
        missing = await c.ask()
        assert missing.reason == "unavailable" and missing.calls == 0
        other = await c.ask([LATEST], "answer", window="two")
        assert other.reason == "answer"
    finally:
        gate.release.set()
    assert (await task).reason == "cancelled" and c.displayed == [other]
    assert all(e.source != "get_order" for prompt in c.prompts for e in prompt.evidence)


@pytest.mark.parametrize("mode", ["future", "failure"])
@offline
async def test_alarm_accepts_future_and_failure_never_starts_work(mode):
    c = Case()
    alarm = asyncio.get_running_loop().create_future()

    def wait_until(deadline):
        if mode == "failure":
            raise RuntimeError("private")
        return alarm

    c.clock.wait_until = wait_until
    r = await c.ask([LOAD], "answer")
    if mode == "failure":
        assert r.reason == "unavailable" and not c.prompts and not c.displayed
        assert "private" not in repr(r)
    else:
        assert r.reason == "answer" and alarm.cancelled()


@offline
async def test_early_read_timeout_is_not_request_expiry():
    from agent_runtime.adapters.reads import read_registry
    from agent_runtime.tools.registry import ToolRegistry

    c = Case()

    async def fail(scope, args):
        raise TimeoutError("private")

    def registry(req):
        return ToolRegistry([replace(t, handler=fail) for t in read_registry(req, c.source).items])

    r = await c.ask([LOAD], "answer", registry=registry)
    assert r.reason == "unavailable" and r.elapsed_ms == 0 and not c.displayed


@offline
async def test_bad_question_time_does_not_supersede_valid_request():
    c = Case()
    gate = Gate()
    task = c.ask([ORDER], "answer", registry=gated(c, {"get_order": gate}, [], []))
    await gate.entered.wait()
    try:
        with pytest.raises(ValueError):
            c.host.begin("one", AT.replace(tzinfo=None))
    finally:
        gate.release.set()
    assert (await task).reason == "answer"
