"""SIM-32 one synthetic closing pattern. No scheduler, messages or automatic adoption."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from restaurant.workflows.trace_lifetime import TraceBook

MANUAL = ("open_worksheet", "enter_total", "enter_total", "back_to_ledger")


@dataclass(frozen=True)
class Closing:
    store: UUID
    event: UUID
    day: date
    steps: tuple[str, ...]
    success: bool
    manual: bool = True


@dataclass(frozen=True)
class Summary:
    successes: int
    days: int
    excluded: dict[str, int]

    @property
    def rate(self):
        return self.successes / self.days if self.days else None


def summarize(book: TraceBook, rows, *, confirmed: bool) -> Summary:
    return _analyze(book, rows, confirmed=confirmed)[0]


def _analyze(book, rows, *, confirmed):
    if confirmed is not True:
        raise PermissionError
    visible = book.results()
    excluded = Counter()
    by_day = defaultdict(list)
    eligible = []
    evidence = set()
    identities = defaultdict(set)
    for row in rows:
        if row.store != book.session.store:
            raise PermissionError
        if (
            type(row.event) is not UUID
            or type(row.day) is not date
            or type(row.manual) is not bool
            or type(row.success) is not bool
            or type(row.steps) is not tuple
            or not all(type(step) is str for step in row.steps)
        ):
            excluded["incomplete"] += 1
            continue
        identities[row.event].add(row)
        eligible.append(row)
    for row in eligible:
        if row.manual is not True:
            excluded["automatic"] += 1
        elif len(identities[row.event]) != 1:
            excluded["conflict"] += 1
        elif visible.get(row.event) != len(row.steps):
            excluded["unavailable"] += 1
        elif row.steps != MANUAL:
            excluded["incomplete"] += 1
        else:
            evidence.add(row.event)
            by_day[row.day].append(row.success)
    successes = 0
    for values in by_day.values():
        successes += any(values)
        if len(values) > 1:
            excluded["duplicate"] += len(values) - 1
    return Summary(successes, len(by_day), dict(excluded)), frozenset(evidence)


@dataclass(frozen=True)
class Scope:
    store: UUID
    task: UUID
    proposal: UUID


class Proposals:
    """One offline run for the manual worksheet sequence, with optional simulation thresholds."""

    def __init__(self, book, rows, *, minimum=None):
        self.policy = minimum is None
        if self.policy:
            minimum = 5
        if type(minimum) is not int or minimum < 1:
            raise ValueError("minimum")
        self.book = book
        self.rows = tuple(rows)
        self.minimum = minimum
        self._responses = {}
        self.shown = None
        self._evidence = frozenset()

    def _live(self):
        if self.shown is None or not self._evidence.issubset(self.book.results()):
            self._responses.clear()
            return False
        return True

    @property
    def responses(self):
        return self._responses.copy() if self._live() else {}

    def show(self, scope: Scope, *, peak: bool, confirmed: bool):
        if scope.store != self.book.session.store:
            raise PermissionError
        if confirmed is not True or peak is not False or self.shown is not None:
            return ("required",)
        summary, evidence = _analyze(self.book, self.rows, confirmed=confirmed)
        if (
            summary.successes < self.minimum
            or (self.policy and 5 * summary.successes < 4 * summary.days)
            or self.book.closing_suppressed()
        ):
            return ("required",)
        self._evidence = evidence
        if not self._evidence.issubset(self.book.results()):
            return ("required",)
        self.shown = scope
        return ("required", "proposal")

    def _check(self, scope):
        if self.shown is None or scope != self.shown:
            raise PermissionError
        if not self._live():
            raise PermissionError

    def reply(self, scope, answer):
        self._check(scope)
        if answer not in ("reject", "silent", "review") or scope in self._responses:
            raise ValueError("reply")
        if answer == "reject" and self.book.closing_suppressed(reject=True):
            raise PermissionError
        self._responses[scope] = (answer, None)

    def correct(self, scope, choice):
        self._check(scope)
        prior = self._responses.get(scope)
        if not prior or prior[1] is not None or choice not in ("skip", "manual"):
            raise ValueError("correction")
        self._responses[scope] = (prior[0], choice)
