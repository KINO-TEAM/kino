"""One synthetic host owns all its window generations, including requests in flight."""

import asyncio
from datetime import datetime
from itertools import count

from ..context.provider import Observation
from ..context.snapshot import Display, Outcome, Request, Session, Stop


class ScreenContextProvider:
    async def collect(self, request: Request) -> Observation:
        return Observation(
            source="screen",
            as_of=request.as_of,
            selected=request.session.selected,
            completeness="complete",
        )


class ScreenHost:
    def __init__(self, display: Display):
        self._display = display
        self._sessions: dict[str, Session] = {}
        self._active: dict[str, tuple[Request, asyncio.Event]] = {}
        self._serials = count(1)

    def set(self, window: str, session: Session) -> None:
        self.close(window)
        self._sessions[window] = Session.model_validate(session)

    def close(self, window: str) -> None:
        """Closing a window or signing out also revokes its next request."""
        self.cancel(window)
        self._sessions.pop(window, None)

    def cancel(self, window: str) -> None:
        old = self._active.pop(window, None)
        if old:
            old[1].set()

    def idle_for(self, window: str, session: Session) -> bool:
        return window not in self._active and self._sessions.get(window) == session

    def begin(self, window: str, at: datetime) -> Request:
        req = Request(
            window=window, serial=next(self._serials), session=self._sessions[window], as_of=at
        )
        self.cancel(window)
        self._active[window] = (req, asyncio.Event())
        return req

    def current(self, request: Request) -> bool:
        active = self._active.get(request.window)
        return (
            active is not None
            and active[0] is request
            and self._sessions.get(request.window) == request.session
        )

    async def invalidated(self, request: Request) -> None:
        if self.current(request):
            await self._active[request.window][1].wait()

    def publish(self, request: Request, outcome: Outcome) -> None:
        if not self.current(request) or (outcome.window, outcome.serial) != (
            request.window,
            request.serial,
        ):
            raise Stop("cancelled")
        try:
            self._display(outcome)
        except Exception as exc:
            # A callback cannot report success or export its exception to the caller.
            raise Stop("unavailable") from exc

    def finish(self, request: Request) -> None:
        if self.current(request):
            self.cancel(request.window)
