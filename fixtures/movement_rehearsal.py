"""One synthetic ingredient. Each test supplies the whole stream, including any inverses."""

from dataclasses import dataclass
from threading import Lock
from uuid import UUID

from fixtures.kitchen_rehearsal import Board, Signal


@dataclass(frozen=True)
class Movement:
    signal: Signal
    delta: int
    undo: UUID | None = None


class Ledger:
    """Single inverse per input is an invariant of this ADR-016 sample only.

    This fixture cannot specify partial returns, cancellation or production timing."""

    def __init__(self, store: UUID, opening: int, plan: list[Movement]):
        if type(opening) is not int or opening < 0:
            raise ValueError("invalid opening quantity")
        self._opening = opening
        self._plan: dict[UUID, Movement] = {}
        self._store = store
        self._history: dict[UUID, Movement] = {}
        self._lock = Lock()
        for m in plan:
            if m.signal.store != store or m.signal.event in self._plan:
                raise ValueError("wrong store or repeated event")
            if type(m.delta) is not int or not m.delta:
                raise ValueError("nonzero integer required")
            self._plan[m.signal.event] = m

    @property
    def history(self) -> tuple[Movement, ...]:
        with self._lock:
            return tuple(self._history.values())

    @property
    def balance(self) -> int:
        return self._opening + sum(m.delta for m in self.history)

    def apply(self, board: Board, move: Movement) -> bool:
        signal = move.signal
        if (
            type(move.delta) is not int
            or type(signal.seq) is not int
            or signal.store != self._store
            or self._plan.get(signal.event) != move
        ):
            return False
        if not any(signal in ticket.history for ticket in board.snapshot()):
            return False
        with self._lock:
            if signal.event in self._history:
                return False
            if any(
                m.signal.order == signal.order
                and m.signal.seq < signal.seq
                and m.signal.event not in self._history
                for m in self._plan.values()
            ):
                return False
            if move.undo is not None:
                source = self._history.get(move.undo)
                if (
                    source is None
                    or source.undo is not None
                    or source.signal.order != signal.order
                    or move.delta != -source.delta
                    or any(m.undo == move.undo for m in self._history.values())
                ):
                    return False
            self._history[signal.event] = move
            return True
