"""A provider observes hints. It cannot confer authority."""

from typing import Literal, Protocol

from pydantic import AwareDatetime

from .snapshot import Request, Selection, Stop, Strict

Completeness = Literal["complete", "partial", "unknown"]


class Observation(Strict):
    source: Literal["screen"]
    selected: Selection | None
    as_of: AwareDatetime
    completeness: Completeness

    def verify(self, request: Request) -> None:
        if self.as_of != request.as_of:
            raise Stop()
        if self.selected is not None and self.selected != request.session.selected:
            raise Stop()
        if self.completeness == "complete" and self.selected != request.session.selected:
            raise Stop()
        if self.completeness == "unknown" and self.selected is not None:
            raise Stop()


class ContextProvider(Protocol):
    async def collect(self, request: Request) -> Observation: ...
