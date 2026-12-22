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
from .runtime import Run, SyntheticModel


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
            self.host.finish(req)
            raise
        task = asyncio.create_task(self._execute(run))
        task.add_done_callback(lambda _: self.host.finish(req))
        return task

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
