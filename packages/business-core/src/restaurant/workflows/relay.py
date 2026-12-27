"""Bounded drain of committed operational signals. One trusted route per consumer."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from restaurant.workflows.operating import Operations


@dataclass(frozen=True)
class Signal:
    store: UUID
    id: UUID
    topic: str
    entity: UUID
    version: int


@dataclass(frozen=True)
class Route:
    """Immutable destination identity. Sender rechecks device, scope and consent before I/O."""

    topic: str
    consumer: str
    send: Callable[[Signal], str]
    check: Callable[[Signal], str | None]
    since: datetime | None = None

    def __post_init__(self):
        if not self.topic or not self.consumer or len(self.consumer) > 100:
            raise ValueError("route")
        # These logical sinks are provisioned with the schema, not per device.
        fixed = {
            "receipt.print": "receipt_bridge",
            "order.ready": "external_ready",
            "kitchen.changed": "local_board",
        }.get(self.topic)
        if fixed is not None:
            if self.consumer != fixed or self.since is not None:
                raise ValueError("fixed consumer")
        elif type(self.since) is not datetime or self.since.utcoffset() is None:
            raise ValueError("registration watermark required")


@dataclass(frozen=True)
class _Claim:
    signal: Signal
    token: UUID
    attempts: int
    lookup: bool


_NEXT = text("""
SELECT s.signal_id,s.entity,s.version,a.state,a.attempts
FROM kino_ops.signals s
LEFT JOIN kino_ops.attempts a ON (a.store_id,a.signal_id,a.consumer)=
    (s.store_id,s.signal_id,:consumer)
WHERE s.store_id=:store AND s.topic=:topic AND NOT s.retired
AND s.created_at > COALESCE(CAST(:since AS timestamptz),'-infinity'::timestamptz)
AND (a.state IS NULL OR (a.state IN ('retry','sending','unknown') AND a.due_at<=:now))
ORDER BY s.created_at,s.signal_id LIMIT 1
""")


@dataclass(frozen=True)
class Relay:
    operations: Operations
    route: Route
    lease: timedelta = timedelta(seconds=30)
    max_age: timedelta = timedelta(minutes=2)

    def __post_init__(self):
        if min(self.lease, self.max_age) <= timedelta():
            raise ValueError("invalid send timeout")

    def _scope(self):
        return dict(
            store=self.operations.store, consumer=self.route.consumer, topic=self.route.topic
        )

    def _claim(self):
        with self.operations._open() as (_, tx):
            scope = self._scope()
            row = tx.db.execute(
                _NEXT, dict(scope, now=tx.now, since=self.route.since)
            ).one_or_none()
            if row is None:
                return None
            signal = Signal(tx.store, row.signal_id, self.route.topic, row.entity, row.version)
            lookup = row.state in ("sending", "unknown")
            count = (row.attempts or 0) + int(not lookup)
            token = uuid4()
            tx.db.execute(
                text("""INSERT INTO kino_ops.attempts
                (store_id,signal_id,consumer,token,state,attempts,due_at)
                VALUES(:store,:signal,:consumer,:token,'sending',:count,:until)
                ON CONFLICT (store_id,signal_id,consumer) DO UPDATE SET
                token=excluded.token,state='sending',attempts=excluded.attempts,due_at=excluded.due_at
                """),
                dict(scope, signal=signal.id, token=token, count=count, until=tx.now + self.lease),
            )
            tx.audit("relay." + signal.topic, "lookup" if lookup else "claim", str(signal.id))
            return _Claim(signal, token, count, lookup)

    def _eligible(self, claim):
        signal = claim.signal
        with self.operations._open() as (_, tx):
            active = tx.db.scalar(
                text("""SELECT TRUE FROM kino_ops.attempts a
                JOIN kino_ops.signals s USING (store_id,signal_id)
                WHERE a.store_id=:store AND a.signal_id=:signal AND a.consumer=:consumer
                AND a.token=:token AND a.state='sending' AND a.due_at>:now
                AND s.topic=:topic AND NOT s.retired
                AND (:lookup OR s.created_at BETWEEN clock_timestamp() - CAST(:age AS interval)
                                                 AND clock_timestamp())"""),
                dict(
                    self._scope(),
                    signal=signal.id,
                    token=claim.token,
                    now=tx.now,
                    lookup=claim.lookup,
                    age=self.max_age,
                ),
            )
            if not active:
                return False
            if signal.topic == "booking.due":
                row = tx.load(tx.store, "booking", signal.entity)
                return (
                    row is not None
                    and row.version == signal.version
                    and row.released
                    and row.due is not None
                    and row.due <= tx.now
                )
            if signal.topic == "order.ready":
                row = tx.load(tx.store, "ticket", signal.entity)
                return (
                    row is not None
                    and row.revision == signal.version
                    and row.state in ("baking", "done")
                    and row.notice == "queued"
                )
            return True

    def _finish(self, claim, result):
        # Unrecognized replies and interrupted sends are never proof of non-delivery.
        if result not in ("confirmed", "manual", "retry", "unknown"):
            result = "unknown"
        if result == "unknown" and claim.lookup:
            result = "manual"
        if result == "retry" and (claim.attempts >= 4 or claim.signal.topic == "receipt.print"):
            result = "manual"
        with self.operations._open() as (_, tx):
            delay = timedelta(seconds=2**claim.attempts)
            updated = tx.db.execute(
                text("""UPDATE kino_ops.attempts SET state=:result,due_at=:due
                WHERE store_id=:store AND signal_id=:signal AND consumer=:consumer
                AND token=:token AND state='sending' AND due_at>:now"""),
                dict(
                    self._scope(),
                    signal=claim.signal.id,
                    token=claim.token,
                    now=tx.now,
                    result=result,
                    due=tx.now + delay,
                ),
            )
            if updated.rowcount != 1:
                return "expired"
            tx.audit("relay." + claim.signal.topic, result, str(claim.signal.id))
            return result

    def poll(self, limit=20):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("batch limit")
        results = []
        for _ in range(limit):
            claim = self._claim()
            if claim is None:
                break
            if not self._eligible(claim):
                outcome = "manual"
            else:
                invoke = self.route.check if claim.lookup else self.route.send
                try:
                    outcome = invoke(claim.signal)
                except OSError:
                    outcome = "unknown"
            results.append(self._finish(claim, outcome))
        return results

    def manual(self, limit=50):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("batch limit")
        with self.operations._open(read_only=True) as (_, tx):
            return [
                Signal(tx.store, r.signal_id, r.topic, r.entity, r.version)
                for r in tx.db.execute(
                    text("""SELECT s.signal_id,s.topic,s.entity,s.version
                  FROM kino_ops.signals s JOIN kino_ops.attempts a USING (store_id,signal_id)
                  WHERE s.store_id=:store AND s.topic=:topic AND a.consumer=:consumer
                  AND a.state='manual' ORDER BY s.created_at,s.signal_id LIMIT :n"""),
                    dict(self._scope(), n=limit),
                )
            ]

    def status(self, entity: UUID, version: int):
        with self.operations._open() as (_, tx):
            return tx.db.scalar(
                text("""SELECT a.state FROM kino_ops.signals s
                JOIN kino_ops.attempts a USING (store_id,signal_id)
                WHERE s.store_id=:store AND s.topic=:topic AND s.entity=:entity
                AND s.version=:version AND a.consumer=:consumer"""),
                dict(self._scope(), entity=entity, version=version),
            )


@dataclass(frozen=True)
class PassResult:
    blocked: tuple[UUID, ...]
    due_tickets: int
    due_bookings: int
    outcomes: tuple[str, ...]


@dataclass
class Worker:
    """One store per worker. No unbounded scan and no event loop or network inside a transaction."""

    operations: Operations
    routes: tuple[Route, ...]
    batch: int = 20
    _anchor: UUID | None = None
    _day: object = None

    def tick(self):
        day = self.operations.business_day()
        if self._day != day:
            self._anchor = None
            self._day = day
        due = self.operations.expire_due(self.batch)
        bookings = self.operations.release_due(self.batch)
        result = self.operations.catch_up(day, anchor=self._anchor, limit=self.batch)
        self._anchor = result.next_anchor
        outcomes = []
        for route in self.routes:
            outcomes.extend(Relay(self.operations, route).poll(self.batch))
        return PassResult(result.blocked, len(due), len(bookings), tuple(outcomes))
