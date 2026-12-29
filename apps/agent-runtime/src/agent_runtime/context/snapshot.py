"""Host-owned, immutable identity. Business time is independent of elapsed time."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt


class Strict(BaseModel):
    model_config = ConfigDict(
        strict=True, frozen=True, extra="forbid", revalidate_instances="always"
    )


class Selection(Strict):
    alias: str = Field(pattern=r"^[A-Z][0-9]{1,5}$")
    version: PositiveInt


class Session(Strict):
    store: str = Field(pattern=r"\S")
    actor: str = Field(pattern=r"\S")
    device: str = Field(pattern=r"\S")
    epoch: int = Field(ge=0)
    selected: Selection | None
    permissions: frozenset[Literal["orders", "kitchen"]]


class Request(Strict):
    window: str = Field(pattern=r"\S")
    serial: PositiveInt
    session: Session
    as_of: AwareDatetime


class Limits(Strict):
    calls: int = Field(ge=0)
    turns: PositiveInt
    parallel: PositiveInt
    timeout_ms: PositiveInt


class Clock(Protocol):
    def now(self) -> int: ...
    def wait_until(self, deadline: int) -> Awaitable[None]: ...


class HostGuard(Protocol):
    def current(self, request: Request) -> bool: ...
    async def invalidated(self, request: Request) -> None: ...


class Stop(Exception):
    """Only bounded reason codes may leave the loop."""

    def __init__(self, reason: str = "denied"):
        self.reason = reason


async def isolated[T](operation: Awaitable[T]) -> T:
    """Injected collaborators cannot set host control flow via an internal exception."""
    try:
        result = await operation
        # A model or adapter may catch CancelledError while finishing cleanup.
        # Its late value must never restart a cancelled request.
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            raise asyncio.CancelledError
        return result
    except Stop as exc:
        raise Stop() from exc


@dataclass(frozen=True)
class Budget:
    request: Request
    guard: HostGuard
    clock: Clock
    limits: Limits
    started: int

    @property
    def deadline(self) -> int:
        return self.started + self.limits.timeout_ms

    def check(self) -> None:
        if not self.guard.current(self.request):
            raise Stop("cancelled")
        if self.clock.now() >= self.deadline:
            raise Stop("timeout")


@dataclass(frozen=True)
class Outcome:
    reason: str
    text: str
    proposals: int
    calls: int
    turns: int
    elapsed_ms: int
    # Host-only delivery address. Never part of the prompt or a diagnostic message.
    window: str | None = field(repr=False)
    serial: int | None = field(repr=False)


Display = Callable[[Outcome], None]
