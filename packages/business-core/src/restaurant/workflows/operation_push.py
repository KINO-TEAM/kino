"""Opt-in reservation reminders. Only the server's approved SDK binding knows the token."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from uuid import UUID, uuid5

from sqlalchemy import text

from restaurant.access.public import AccessError, Permission, StoreContext
from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key
from restaurant.workflows.operating import Operations
from restaurant.workflows.operation_codec import loads
from restaurant.workflows.relay import Relay, Route, Signal
from restaurant.workflows.reservations import Schedule

_TOPIC = "booking.due"


def read_schedule(ops: Operations, ref: UUID) -> Schedule | None:
    """Re-read the current POS revision, including cancellations, with no push dependency."""
    if type(ref) is not UUID:
        raise ValueError("invalid reservation")
    with ops._open(Permission.ORDER_READ) as (_, tx):
        row = tx.load(tx.store, "booking", ref)
        if row is not None and (
            type(row) is not Schedule or (row.store, row.ref) != (tx.store, ref)
        ):
            raise PermissionError
        return row


@dataclass(frozen=True, slots=True)
class Registration:
    """One server-authorized device and consent generation. Endpoint is an opaque ID."""

    store: UUID
    device: UUID
    generation: int
    endpoint: UUID

    def __post_init__(self):
        if (
            any(type(i) is not UUID for i in (self.store, self.device, self.endpoint))
            or type(self.generation) is not int
            or not 1 <= self.generation < 2**63
        ):
            raise ValueError("invalid registration")

    @property
    def consumer(self) -> str:
        return f"booking-push:{self.device.hex}:{self.generation}:{self.endpoint.hex}"

    @property
    def identity(self) -> tuple:
        return self.store, self.device, self.generation, self.endpoint


@dataclass(frozen=True, slots=True)
class Notice:
    registration: Registration
    signal: Signal

    def __post_init__(self):
        s = self.signal
        if (
            type(self.registration) is not Registration
            or type(s) is not Signal
            or type(s.store) is not UUID
            or s.store != self.registration.store
            or type(s.topic) is not str
            or s.topic != _TOPIC
            or type(s.id) is not UUID
            or type(s.entity) is not UUID
            or type(s.version) is not int
            or s.version < 1
        ):
            raise ValueError("invalid reminder")

    @property
    def key(self) -> UUID:
        r = self.registration
        s = self.signal
        return uuid5(s.id, f"{r.store}:{r.consumer}:{s.entity}:{s.version}")


@dataclass(frozen=True, slots=True)
class Reply:
    notice: Notice
    state: str


@dataclass(frozen=True, slots=True)
class Endpoint:
    registration: Registration
    consented: bool
    enabled: bool
    send: Callable[[Notice], Reply]
    check: Callable[[Notice], Reply]

    def matches(self, registration: Registration) -> bool:
        return (
            type(self.registration) is Registration
            and self.registration == registration
            and self.consented is True
            and self.enabled is True
            and callable(self.send)
            and callable(self.check)
        )

    def invoke(self, notice: Notice, *, lookup: bool) -> str:
        if (
            type(notice) is not Notice
            or type(lookup) is not bool
            or not self.matches(notice.registration)
        ):
            return "manual"
        uncertain = "manual" if lookup else "unknown"
        try:
            reply = (self.check if lookup else self.send)(notice)
        except Exception:
            # Neither the exception nor provider payloads may reach the store or logs.
            return uncertain
        if (
            type(reply) is not Reply
            or type(reply.notice) is not Notice
            or reply.notice != notice
            or type(reply.state) is not str
        ):
            return uncertain
        if reply.state == "accepted":
            return "confirmed"
        if reply.state in ("rejected", "not_delivered"):
            return "manual"
        return uncertain


@dataclass(frozen=True, slots=True)
class Enrolment:
    registration: Registration
    since: datetime
    watermark: datetime
    active: bool

    def allows(
        self,
        notice: Notice,
        row: Schedule | None,
        created: datetime,
        now: datetime,
        *,
        reconcile=False,
    ) -> bool:
        # The schedule uses the application clock. Signals use PostgreSQL clock_timestamp().
        signal = notice.signal
        return (
            self.active is True
            and self.registration == notice.registration
            and created > self.watermark
            and type(row) is Schedule
            and type(row.version) is int
            and (row.store, row.ref, row.version) == (signal.store, signal.entity, signal.version)
            and row.released is True
            and row.due is not None
            and self.since <= row.due <= now
            and (reconcile or now <= row.at)
        )

    def save(self, tx):
        grant = self.registration
        value = (grant.identity, self.since, self.watermark, self.active)
        tx.save(tx.store, "push-device", grant.device, value)

    @classmethod
    def decode(cls, store, device, value):
        identity, since, watermark, active = value
        grant = Registration(*identity)
        if (grant.store, grant.device) != (store, device) or type(active) is not bool:
            raise PermissionError
        if any(type(at) is not datetime or at.utcoffset() is None for at in (since, watermark)):
            raise ValueError("invalid registration time")
        return cls(grant, since, watermark, active)

    @classmethod
    def read(cls, tx, device):
        value = tx.load(tx.store, "push-device", device)
        return None if value is None else cls.decode(tx.store, device, value)


@dataclass(frozen=True, slots=True)
class Evidence:
    state: str | None
    received_at: datetime | None


def _trusted(port, *args):
    if callable(port):
        try:
            return port(*args)
        except Exception:
            pass
    raise PermissionError


def _command(tx, action, key, request, apply):
    scope = (tx.store, tx.actor, "push." + action, key)
    prior = tx.prior(scope)
    if prior is not None:
        if prior[0] != request:
            raise KeyReused
        if prior[1] is not None:
            return prior[1]
    try:
        with tx.savepoint():
            result = apply()
    except BusinessRejected as exc:
        tx.record(scope, request, None, exc.code)
        raise
    tx.record(scope, request, result, "accepted")
    return result


_ATTEMPT = text("""
    SELECT s.created_at, a.token, a.state, a.due_at
    FROM kino_ops.signals s JOIN kino_ops.attempts a USING (store_id, signal_id)
    WHERE s.store_id=:store AND s.signal_id=:signal AND s.topic='booking.due'
      AND s.entity=:ref AND s.version=:version AND NOT s.retired AND a.consumer=:consumer
""")


@dataclass(frozen=True)
class ReservationPush:
    ops: Operations
    allow: Callable[[StoreContext, str, Registration, Signal | None], bool] | None = None
    bind: Callable[[UUID, UUID], Endpoint] | None = None
    verify_receipt: Callable[[UUID, object], Notice] | None = None

    @property
    def configured(self) -> bool:
        return all(callable(port) for port in (self.allow, self.bind, self.verify_receipt))

    def _authorize(self, ctx, action, grant, signal=None):
        if (
            type(grant) is not Registration
            or grant.store != ctx.store_id
            or _trusted(self.allow, ctx, action, grant, signal) is not True
        ):
            raise PermissionError

    def _endpoint(self, grant):
        endpoint = _trusted(self.bind, grant.store, grant.device)
        if type(endpoint) is not Endpoint or not endpoint.matches(grant):
            raise PermissionError
        return endpoint

    def register(self, grant: Registration, key: str) -> Registration:
        validate_key(key)
        if not self.configured:
            raise PermissionError
        with self.ops._open() as (ctx, _):
            self._authorize(ctx, "register", grant)
        self._endpoint(grant)
        return self._change(grant, key, "register")

    def revoke(self, grant: Registration, key: str) -> Registration:
        # Withdrawal must remain possible even if the provider is offline.
        validate_key(key)
        return self._change(grant, key, "revoke")

    def _change(self, grant, key, action):
        with self.ops._open() as (ctx, tx):
            self._authorize(ctx, action, grant)

            def change():
                old = Enrolment.read(tx, grant.device)
                if action == "revoke":
                    if old is None or old.registration != grant:
                        raise BusinessRejected("STALE")
                    replace(old, active=False).save(tx)
                elif old is None or grant.generation > old.registration.generation:
                    watermark = tx.db.scalar(text("SELECT clock_timestamp()"))
                    Enrolment(grant, tx.now, watermark, True).save(tx)
                elif not old.active or old.registration != grant:
                    raise BusinessRejected("STALE")
                return grant.identity

            _command(tx, action, key, grant.identity, change)
            return grant

    def routes(self) -> tuple[Route, ...]:
        if not self.configured:
            return ()
        routes = []
        with self.ops._open() as (ctx, tx):
            devices = tx.db.execute(
                text("""SELECT ref, value FROM kino_ops.entries
                    WHERE store_id=:s AND kind='push-device' ORDER BY ref"""),
                dict(s=tx.store),
            )
            for ref, value in devices:
                try:
                    row = Enrolment.decode(tx.store, loads(ref, tx.store), loads(value, tx.store))
                except (ValueError, TypeError, KeyError, OverflowError, PermissionError):
                    # Never route corrupted, unscoped or ambiguous consent. A different
                    # device's valid enrolment is independent of this record.
                    continue
                if not row.active:
                    continue
                grant = row.registration
                try:
                    self._authorize(ctx, "route", grant)
                except PermissionError:
                    continue
                routes.append(
                    Route(
                        _TOPIC,
                        grant.consumer,
                        partial(self._deliver, grant, False),
                        partial(self._deliver, grant, True),
                        since=row.watermark,
                    )
                )
        return tuple(routes)

    def poll(self, limit=20) -> list[str]:
        routes = self.routes()
        if not routes:
            return []
        self.ops.release_due(limit)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("batch limit")
        outcomes = []
        for route in routes:
            try:
                outcomes.extend(Relay(self.ops, route).poll(limit))
            except (BusinessRejected, ValueError, TypeError, KeyError, OverflowError):
                # The previous claim remains fenced. Never convert an unknown send to retry.
                outcomes.append("unknown")
        return outcomes

    def _current(self, ctx, tx, notice, action):
        grant, signal = notice.registration, notice.signal
        self._authorize(ctx, action, grant, signal)
        row = Enrolment.read(tx, grant.device)
        if row is None or not row.active or row.registration != grant:
            raise PermissionError
        attempt = tx.db.execute(
            _ATTEMPT,
            dict(
                store=tx.store,
                signal=signal.id,
                ref=signal.entity,
                version=signal.version,
                consumer=grant.consumer,
            ),
        ).one_or_none()
        schedule = tx.load(tx.store, "booking", signal.entity)
        if attempt is None or not row.allows(
            notice, schedule, attempt.created_at, tx.now, reconcile=action in ("ack", "check")
        ):
            raise BusinessRejected("STALE")
        if action != "ack" and (attempt.state != "sending" or attempt.due_at <= tx.now):
            raise BusinessRejected("EXPIRED")
        return attempt

    def _deliver(self, grant, lookup, signal):
        action = "check" if lookup else "send"
        try:
            notice = Notice(grant, signal)
            with self.ops._open() as (ctx, tx):
                lease = self._current(ctx, tx, notice, action).token
            endpoint = self._endpoint(grant)
            with self.ops._open() as (ctx, tx):
                if self._current(ctx, tx, notice, action).token != lease:
                    return "manual"
                identity = (signal.id, grant.consumer)
                prior = tx.load(tx.store, "push-intent", identity)
                if lookup:
                    if prior != notice.key:
                        return "manual"
                elif prior is not None:
                    return "manual"
                else:
                    tx.save(tx.store, "push-intent", identity, notice.key)
                    tx.audit("push.send", "reserved", str(notice.key))
        except (AccessError, BusinessRejected, PermissionError, ValueError):
            return "manual"
        return endpoint.invoke(notice, lookup=lookup)

    def acknowledge(self, proof: object, key: str) -> datetime:
        validate_key(key)
        if not self.configured:
            raise PermissionError
        notice = _trusted(self.verify_receipt, self.ops.store, proof)
        if type(notice) is not Notice or notice.registration.store != self.ops.store:
            raise PermissionError
        grant, signal = notice.registration, notice.signal
        with self.ops._open() as (ctx, tx):
            self._current(ctx, tx, notice, "ack")
        self._endpoint(grant)
        with self.ops._open() as (ctx, tx):
            attempt = self._current(ctx, tx, notice, "ack")
            if tx.load(tx.store, "push-intent", (signal.id, grant.consumer)) != notice.key:
                raise PermissionError

            def receive():
                if attempt.state != "confirmed":
                    raise BusinessRejected("NOT_SENT")
                received = tx.load(tx.store, "push-receipt", notice.key)
                if received is None:
                    received = tx.now
                    tx.save(tx.store, "push-receipt", notice.key, received)
                return received

            return _command(tx, "ack", key, notice.key, receive)

    def status(self, grant: Registration, ref: UUID, version: int) -> Evidence:
        if type(ref) is not UUID or type(version) is not int or version < 1:
            raise ValueError("invalid reservation")
        with self.ops._open(Permission.ORDER_READ) as (ctx, tx):
            return self.status_in(ctx, tx, grant, ref, version)

    def status_in(self, ctx, tx, grant: Registration, ref: UUID, version: int) -> Evidence:
        """Allow a combined order view to read the same revision under the same lock."""
        tx.check(ctx.store_id, ctx.user.id)
        if (self.ops.store, self.ops.user.id) != (tx.store, ctx.user.id):
            raise PermissionError
        if type(ref) is not UUID or type(version) is not int or version < 1:
            raise ValueError("invalid reservation")
        self._authorize(ctx, "status", grant)
        row = tx.db.execute(
            text("""SELECT s.signal_id,a.state FROM kino_ops.signals s
                JOIN kino_ops.attempts a USING (store_id,signal_id)
                WHERE s.store_id=:s AND s.topic='booking.due' AND s.entity=:ref
                AND s.version=:v AND a.consumer=:consumer"""),
            dict(s=tx.store, ref=ref, v=version, consumer=grant.consumer),
        ).one_or_none()
        if row is None:
            return Evidence(None, None)
        notice = Notice(grant, Signal(tx.store, row.signal_id, _TOPIC, ref, version))
        pinned = tx.load(tx.store, "push-intent", (row.signal_id, grant.consumer))
        if pinned is not None and pinned != notice.key:
            raise PermissionError
        return Evidence(row.state, tx.load(tx.store, "push-receipt", notice.key))
