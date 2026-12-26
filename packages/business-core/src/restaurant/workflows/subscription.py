"""SIM-14 serialized practice callbacks. Notifications never supply ticket contents."""

from collections import Counter, deque
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from time import monotonic_ns
from typing import Literal
from uuid import UUID


@dataclass(frozen=True)
class Session:
    store: UUID
    actor: UUID
    epoch: int


@dataclass(frozen=True)
class Ticket:
    store: UUID
    order: UUID
    number: int
    channel: str
    version: int
    status: str


Phase = Literal["subscribe", "refresh", "hint"]
Outcome = Literal["ok", "error", "gap", "stale", "interrupted"]


class LocalMetrics:
    """In-memory measurements for the serialized subscription path only."""

    def __init__(self, capacity: int):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self.latencies_ns: deque[tuple[Phase, int]] = deque(maxlen=capacity)
        self.failures: Counter[tuple[Phase, Outcome]] = Counter()
        self.stale_hints = 0

    def record(self, phase: Phase, outcome: Outcome, elapsed_ns: int | None):
        if type(phase) is not str or type(outcome) is not str:
            return
        if phase == "hint" and outcome == "stale":
            self.stale_hints += 1
        elif phase in ("subscribe", "refresh"):
            if outcome in ("error", "gap", "interrupted"):
                self.failures[phase, outcome] += 1
            elif outcome == "ok" and type(elapsed_ns) is int and elapsed_ns >= 0:
                self.latencies_ns.append((phase, elapsed_ns))


class Subscription:
    def __init__(
        self,
        source,
        *,
        device: UUID | None = None,
        metrics: LocalMetrics | None = None,
        clock_ns: Callable[[], int] = monotonic_ns,
    ):
        self.source = source
        self.device = device
        self._metrics = metrics
        self._clock_ns = clock_ns
        self.session = None
        self.generation = 0
        self.detach = None
        self.rows = None
        self.minimum = {}
        self.loading = False

    def _start(self):
        if self._metrics is not None:
            with suppress(Exception):
                return self._clock_ns()
        return None

    def _record(self, phase: Phase, outcome: Outcome, started: int | None = None):
        if self._metrics is None:
            return
        # A broken clock or recorder must not change the source's result or exception.
        with suppress(Exception):
            elapsed = None
            if outcome == "ok":
                if started is None:
                    return
                elapsed = self._clock_ns() - started
            self._metrics.record(phase, outcome, elapsed)

    def close(self):
        self.generation += 1
        self.rows = self.session = None
        self.minimum = {}
        self.loading = False
        detach, self.detach = self.detach, None
        if detach:
            detach()

    def _active(self, generation):
        if generation != self.generation or self.session is None:
            return False
        if self.source.authorized(self.session) is not True:
            self.close()
            return False
        return generation == self.generation

    def current(self):
        if self._active(self.generation) and self.rows is not None:
            return self.rows.copy()
        return None

    def connect(self, session):
        # A transport reconnect must not lower a live session's version floor.
        minimum = self.minimum if self.session == session else {}
        self.close()
        self.session = session
        self.minimum = minimum
        generation = self.generation
        if not self._active(generation):
            raise PermissionError

        def notify(store, order, version):
            if not self._active(generation) or store != session.store:
                return
            if (
                not isinstance(order, UUID)
                or type(version) is not int
                or not 1 <= version <= 2**53 - 1
            ):
                return
            floor = self.minimum.get(order, 0)
            if version < floor or (version == floor and (self.rows is not None or self.loading)):
                self._record("hint", "stale")
                return
            self.minimum[order] = version
            if not self.loading:
                try:
                    self.refresh()
                except OSError:
                    if self.generation == generation:
                        self.close()

        self.loading = True
        started = self._start()
        try:
            detach = self.source.subscribe(session, notify)
        except Exception:
            self._record("subscribe", "error")
            if self.generation == generation:
                self.close()
            raise
        if not self._active(generation):
            detach()
            self._record("subscribe", "interrupted")
            return
        self.detach = detach
        self.loading = False
        self._record("subscribe", "ok", started)
        try:
            self.refresh()
        except Exception:
            if self.generation == generation:
                self.close()
            raise

    def refresh(self):
        generation = self.generation
        if self.loading or not self._active(generation):
            return
        self.loading = True
        self.rows = None
        started = self._start()
        outcome: Outcome = "error"
        try:
            # One catch-up pass for a notification concurrent with pagination.
            # Remain unavailable on a persistent gap until the caller retries.
            for _ in range(2):
                baseline = self.minimum.copy()
                latest = {}
                for page in self.source.pages(self.session):
                    if not self._active(generation):
                        outcome = "interrupted"
                        return
                    for row in page:
                        if row.store != self.session.store:
                            self.close()
                            raise PermissionError
                        if type(row.version) is not int or row.version < 1:
                            return
                        old = latest.get(row.order)
                        if old and old.version == row.version and old != row:
                            return
                        if not old or row.version > old.version:
                            latest[row.order] = row
                if not self._active(generation):
                    outcome = "interrupted"
                    return
                # Only a complete authoritative scan can retire an absent order.
                # A hint received during this scan requires a fresh pass if absent.
                if all(
                    (latest[k].version >= v if k in latest else baseline.get(k) == v)
                    for k, v in self.minimum.items()
                ):
                    self.rows = latest
                    self.minimum = {k: r.version for k, r in latest.items()}
                    outcome = "ok"
                    return
            outcome = "gap"
        finally:
            if generation == self.generation:
                self.loading = False
            self._record("refresh", outcome, started)


def confirmed_on_both(left: Subscription, right: Subscription, expected: Ticket) -> bool:
    """Check the last complete reads without initiating a read or using telemetry."""
    if (
        not isinstance(left.device, UUID)
        or not isinstance(right.device, UUID)
        or left.device == right.device
    ):
        return False
    for view in (left, right):
        rows = view.current()
        if rows is None or rows.get(expected.order) != expected:
            return False
    return True
