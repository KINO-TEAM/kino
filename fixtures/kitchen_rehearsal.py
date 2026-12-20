"""In-memory ADR-016 test fixture. No subscription, database, or kitchen policy."""

from dataclasses import dataclass
from threading import Lock
from uuid import UUID, uuid4


@dataclass(frozen=True)
class Signal:
    store: UUID
    order: UUID
    event: UUID
    seq: int
    value: UUID


@dataclass(frozen=True)
class Ticket:
    id: UUID
    history: tuple[Signal, ...]


class Board:
    """One store per fixture. The test supplies every permitted edge, including the first."""

    def __init__(self, store: UUID, edges: set[tuple[UUID | None, UUID]]):
        self._store = store
        self._edges = frozenset(edges)
        self._seen: set[UUID] = set()
        self._tickets: dict[UUID, Ticket] = {}
        self._lock = Lock()

    def accept(self, signal: Signal) -> bool:
        with self._lock:
            if signal.store != self._store or signal.event in self._seen:
                return False
            ticket = self._tickets.get(signal.order)
            history = ticket.history if ticket else ()
            if type(signal.seq) is not int or signal.seq != len(history) + 1:
                return False
            previous = history[-1].value if history else None
            if (previous, signal.value) not in self._edges:
                return False
            self._tickets[signal.order] = Ticket(
                ticket.id if ticket else uuid4(), (*history, signal)
            )
            self._seen.add(signal.event)
            return True

    def snapshot(self) -> tuple[Ticket, ...]:
        with self._lock:
            return tuple(self._tickets.values())
