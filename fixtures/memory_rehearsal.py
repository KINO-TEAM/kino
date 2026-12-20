"""OPS-02 test double. No default store, policy engine, transport or model tools.
The host injects synthetic read scopes and an independent source registry.
A matching reviewer is only a provenance check. D04 reviewer authority is out of scope.
Retaining evidence during a pause is a fixture assumption, not a retention policy.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from uuid import UUID


@dataclass(frozen=True)
class Scope:
    store: UUID
    reader: UUID
    item: UUID


@dataclass(frozen=True)
class CandidateSet:
    choices: tuple[UUID, ...]
    required: tuple[str, ...]
    can_write: bool
    approved: bool


@dataclass(frozen=True)
class Evidence:
    scope: Scope
    choice: UUID
    source: UUID | None
    confirmed_by: UUID | None
    confirmed_at: datetime | None
    expires: datetime | None


def _instant(t: datetime | None) -> datetime | None:
    if not isinstance(t, datetime) or t.utcoffset() is None:
        return None
    return t.astimezone(UTC)


class Memory:
    def __init__(self, rows: Iterable[Evidence], *, sources: Mapping[UUID, Evidence]):
        self._rows = tuple(rows)
        self._sources = dict(sources)
        self._stopped = False

    def stop(self) -> None:
        self._stopped = True

    def audit(self, scope: Scope) -> tuple[Evidence, ...]:
        """Same-scope evidence survives a pause, including rejected rows."""
        return tuple(row for row in self._rows if row.scope == scope)

    def _read(self, scope: Scope) -> tuple[Evidence, ...]:
        return self.audit(scope)

    def preference(self, scope: Scope, now: datetime) -> UUID | None:
        when = _instant(now)
        if self._stopped or when is None:
            return None
        choices = set()
        for row in self._read(scope):
            if row.scope != scope or row.source is None or row.confirmed_by is None:
                continue
            if self._sources.get(row.source) != row:
                continue
            start, end = _instant(row.confirmed_at), _instant(row.expires)
            if start is not None and end is not None and start <= when < end:
                choices.add(row.choice)
        # No tie breaker for contradictory current evidence.
        return next(iter(choices)) if len(choices) == 1 else None


def suggest(
    scope: Scope, candidates: CandidateSet, now: datetime, memory: Memory | None = None
) -> CandidateSet:
    """Only sort items that were already available. Never fill a required selection."""
    if memory is None:
        return candidates
    preferred = memory.preference(scope, now)
    if preferred is None or preferred not in candidates.choices:
        return candidates
    ranked = sorted(candidates.choices, key=lambda option: option != preferred)
    return replace(candidates, choices=tuple(ranked))
