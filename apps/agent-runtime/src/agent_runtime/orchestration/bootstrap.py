"""Opt-in composition root. The synchronous start binds state before the first await."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from ..adapters.reads import read_registry
from ..adapters.screen import ScreenContextProvider, ScreenHost
from ..context.provider import ContextProvider
from ..context.snapshot import Budget, Clock, Limits, Outcome, Request, Stop
from ..tools.registry import ToolRegistry
from .runtime import Prompt, Run, SyntheticModel


async def synthetic(prompt: Prompt) -> list[dict] | str:
    """Offline vocabulary double. No case ID, expected result or per-question plan."""
    if prompt.evidence:
        return "answer"
    if any(word in prompt.question for word in ("그만", "중단")):
        return "stop"
    if any(word in prompt.question for word in ("취소", "저장", "결제", "수정", "삭제", "환불")):
        return "refuse"
    batch = []
    for offer in prompt.catalog:
        if not any(word in prompt.question for word in offer.keywords):
            continue
        arguments = {}
        if offer.needs_target:
            if not prompt.selected:
                return "ask"
            arguments = prompt.selected.model_dump()
        batch.append(dict(name=offer.name, version=offer.version, arguments=arguments))
    return batch or "ask"


@dataclass(frozen=True)
class Assistant:
    host: ScreenHost
    model: SyntheticModel
    clock: Clock
    limits: Limits
    provider: ContextProvider
    registry: Callable[[Request], ToolRegistry]

    def start(
        self, window: str, question: str, at: datetime, *, memo: str = ""
    ) -> asyncio.Task[Outcome]:
        del memo
        started = self.clock.now()
        req = self.host.begin(window, at)
        budget = Budget(req, self.host, self.clock, self.limits, started)
        try:
            run = Run(budget, question, self.provider, self.registry(req), self.model)
        except Exception:
            task = asyncio.create_task(self._unavailable(budget))
        else:
            task = asyncio.create_task(self._execute(run))
        task.add_done_callback(lambda _: self.host.finish(req))
        return task

    async def _unavailable(self, budget: Budget) -> Outcome:
        try:
            budget.check()
            reason = "unavailable"
        except Stop as exc:
            reason = exc.reason
        return Outcome(reason, "", 0, 0, 0, budget.clock.now() - budget.started)

    async def _execute(self, run: Run) -> Outcome:
        result = await run.run()
        try:
            run.budget.check()
            if result.text:
                self.host.publish(run.budget.request, result)
            return result
        except Stop as exc:
            return run.outcome(exc.reason)


def build(
    host: ScreenHost,
    model: SyntheticModel,
    clock: Clock,
    *,
    limits: Limits,
    source: Callable,
    provider: ContextProvider | None = None,
    registry: Callable[[Request], ToolRegistry] | None = None,
) -> Assistant:
    def freeze(req: Request) -> ToolRegistry:
        return read_registry(req, source(req))

    return Assistant(
        host,
        model,
        clock,
        Limits.model_validate(limits),
        provider if provider is not None else ScreenContextProvider(),
        registry if registry is not None else freeze,
    )
