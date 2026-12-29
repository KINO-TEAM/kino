"""Opt-in composition root. The synchronous start binds state before the first await."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from pydantic import ValidationError

from ..adapters.reads import read_registry
from ..adapters.screen import ScreenContextProvider, ScreenHost
from ..context.provider import ContextProvider
from ..context.snapshot import Budget, Clock, Limits, Outcome, Request, Stop
from ..tools.registry import ToolRegistry
from .openclaw import openclaw
from .runtime import Loop, Run, SyntheticModel


@dataclass(frozen=True)
class Assistant:
    host: ScreenHost
    model: SyntheticModel
    loop: Loop
    clock: Clock
    limits: Limits
    provider: ContextProvider
    registry: Callable[[Request], ToolRegistry]
    before_display: Callable[[Run, Outcome], Outcome] | None = None

    def start(
        self, window: str, question: str, at: datetime, *, memo: str = ""
    ) -> asyncio.Task[Outcome]:
        """Ignore memo entirely. Await the task for status, including non-displayable failures."""
        del memo
        started = self.clock.now()
        try:
            req = self.host.begin(window, at)
        except (KeyError, ValidationError):
            return asyncio.create_task(self._unavailable(started))
        budget = Budget(req, self.host, self.clock, self.limits, started)
        try:
            run = Run(budget, question, self.provider, self.registry(req), self.model, self.loop)
        except Exception:
            task = asyncio.create_task(self._unavailable(started, budget))
        else:
            task = asyncio.create_task(self._execute(run))
        task.add_done_callback(lambda _: self.host.finish(req))
        return task

    async def _unavailable(self, started: int, budget: Budget | None = None) -> Outcome:
        try:
            if budget is not None:
                budget.check()
            reason = "unavailable"
        except Stop as exc:
            reason = exc.reason
        return Outcome(
            reason,
            "",
            0,
            0,
            0,
            self.clock.now() - started,
            budget.request.window if budget else None,
            budget.request.serial if budget else None,
        )

    async def _execute(self, run: Run) -> Outcome:
        result = await run.run()
        try:
            run.budget.check()
            if self.before_display is not None:
                result = self.before_display(run, result)
                run.budget.check()
            if result.text:
                self.host.publish(run.budget.request, result)
            return result
        except Stop as exc:
            return run.outcome(exc.reason)
        except Exception:
            return run.outcome("unavailable")


def build(
    host: ScreenHost,
    model: SyntheticModel,
    clock: Clock,
    *,
    loop: Loop = openclaw,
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
        loop,
        clock,
        Limits.model_validate(limits),
        provider if provider is not None else ScreenContextProvider(),
        registry if registry is not None else freeze,
    )
