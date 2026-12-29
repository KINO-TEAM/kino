"""Opt-in, process-local kitchen suggestions. The host supplies approved Core signals."""

from asyncio import Task
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, PositiveInt

from ..context.snapshot import Outcome, Session, Stop, Strict
from ..tools.registry import Load
from .bootstrap import Assistant
from .runtime import Prompt, Run


class Signal(Strict):
    session: Session
    observed_at: AwareDatetime
    busy_since: AwareDatetime
    valid_until: AwareDatetime
    suggestion: Literal["extend", "consider_pause"]
    pizzas: PositiveInt


async def kitchen_only(prompt: Prompt):
    if prompt.evidence:
        return "answer"
    return [dict(name="get_kitchen_load", version=1, arguments={})]


@dataclass
class KitchenWatch:
    """One per session. Call poll on a change; current returns None on rejection or disconnect."""

    app: Assistant
    window: str
    current: Callable[[], Signal | None]
    now: Callable[[], datetime]
    enabled: bool = False
    _shown: Signal | None = field(default=None, init=False, repr=False)

    def _fresh(self, event: Signal) -> bool:
        return (
            self.enabled is True
            and "kitchen" in event.session.permissions
            and event.busy_since <= event.observed_at <= self.now() < event.valid_until
            and event.valid_until - event.observed_at <= timedelta(seconds=10)
        )

    def _active(self) -> Signal | None:
        if self.enabled is not True:
            return None
        try:
            raw = self.current()
            if raw is not None:
                event = Signal.model_validate(raw)
                if self._fresh(event):
                    return event
        except Exception:
            # A lost session or failing host callback revokes the suggestion.
            return None
        return None

    def poll(self) -> Task[Outcome] | None:
        event = self._active()
        if event is None or not self.app.host.idle_for(self.window, event.session):
            return None
        if (
            self._shown
            and self._shown.session == event.session
            and (
                event.observed_at <= self._shown.observed_at
                or (
                    self._shown.busy_since == event.busy_since
                    and self._shown.suggestion == event.suggestion
                )
            )
        ):
            return None

        def confirm(run: Run, result: Outcome) -> Outcome:
            if result.reason != "answer" or len(run.evidence) != 1:
                raise Stop("unavailable")
            fact = run.evidence[0]
            if (
                fact.source != "get_kitchen_load"
                or fact.completeness != "complete"
                or not isinstance(fact.data, Load)
                or fact.data.pizzas != event.pizzas
                or self._active() != event
            ):
                raise Stop("cancelled")
            advice = (
                "조리시간 연장을 검토해 주세요."
                if event.suggestion == "extend"
                else "일시중지가 필요한지 확인해 주세요."
            )
            return replace(result, text=f"{result.text} · {advice}")

        def remember(task: Task[Outcome]) -> None:
            if (
                not task.cancelled()
                and task.exception() is None
                and task.result().reason == "answer"
            ):
                self._shown = event

        app = replace(self.app, model=kitchen_only, before_display=confirm)
        task = app.start(self.window, "주방 대기량", event.observed_at)
        task.add_done_callback(remember)
        return task
