"""Opt-in Core workflows. Only trusted server ports can attest sources and bind devices."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from uuid import UUID

from sqlalchemy import text

from restaurant.access.public import AccessError, Permission, StoreContext
from restaurant.integrations.public import links
from restaurant.shared.idempotency import BusinessRejected, validate_key
from restaurant.workflows.operating import Operations
from restaurant.workflows.operation_codec import loads
from restaurant.workflows.ready_notice import ready_target
from restaurant.workflows.slips import Slip


@dataclass(frozen=True, slots=True)
class VerifiedOrder:
    """An approved key and responsibility for an existing KINO order revision."""

    link: links.Link
    kind: str
    owner: str

    def __post_init__(self):
        if (
            type(self.link) is not links.Link
            or self.link.cancelled
            or type(self.kind) is not str
            or type(self.owner) is not str
            or (self.kind, self.owner)
            not in {("delivery", "platform"), ("delivery", "store"), ("takeout", "customer")}
        ):
            raise ValueError("unverified fulfillment")

    @property
    def destination(self) -> str:
        return ready_target(self.kind, self.owner, self.link.source.channel)


@dataclass(frozen=True, slots=True)
class Dispatch:
    store: UUID
    key: UUID
    entity: UUID
    version: int
    destination: str
    endpoint: UUID
    source: links.Source | None


@dataclass(frozen=True, slots=True)
class Acknowledgement:
    store: UUID
    endpoint: UUID
    key: UUID
    entity: UUID
    status: str


@dataclass(frozen=True, slots=True)
class Endpoint:
    """Server binding to one approved account or terminal registration generation."""

    store: UUID
    destination: str
    id: UUID
    send: Callable[[Dispatch], Acknowledgement]
    check: Callable[[Dispatch], Acknowledgement]

    def invoke(self, job: Dispatch, *, lookup: bool) -> str:
        if (
            type(job) is not Dispatch
            or type(lookup) is not bool
            or type(job.version) is not int
            or job.version < 1
            or any(type(x) is not UUID for x in (job.store, job.key, job.entity, job.endpoint))
            or (self.store, self.destination, self.id) != (job.store, job.destination, job.endpoint)
        ):
            return "manual"
        if job.destination in ("agency", "bridge"):
            if job.source is not None:
                return "manual"
        elif type(job.source) is not links.Source or (job.source.store, job.source.channel) != (
            job.store,
            job.destination,
        ):
            return "manual"
        uncertain = "manual" if lookup else "unknown"
        try:
            ack = (self.check if lookup else self.send)(job)
        except Exception:
            # Provider exceptions may contain sensitive payloads. Never interpolate or retry.
            return uncertain
        if (
            type(ack) is not Acknowledgement
            or (ack.store, ack.endpoint, ack.key, ack.entity)
            != (job.store, job.endpoint, job.key, job.entity)
            or type(ack.status) is not str
        ):
            return uncertain
        printing = job.destination == "bridge"
        if ack.status == ("printed" if printing else "confirmed"):
            return "confirmed"
        if ack.status == "not_delivered" and not printing:
            return "retry"
        if ack.status in ("not_delivered", "failed", "manual"):
            return "manual"
        return uncertain


def _approved(port, *args):
    """Never propagate provider messages or payloads through the service boundary."""
    if port is not None:
        try:
            return port(*args)
        except Exception:
            pass
    raise PermissionError


def _original(tx, link):
    sale = tx.load(tx.store, "sale", link.order)
    if sale is None:
        raise BusinessRejected("UNCONFIRMED")
    sale.check_scope(tx.store, link.order)
    if (
        sale.order.cancelled
        or sale.order.version != link.version
        or sale.bill.order_day != link.source.day
    ):
        raise BusinessRejected("REFRESH")


@dataclass(frozen=True, slots=True)
class CancellationReview:
    """External fact only. Never authorize an internal cancellation or refund."""

    order: UUID | None
    action: str


def _identity(source):
    return source.channel, source.number


def _check_source(tx, source):
    # Account and business day are corroborating facts, not a way to reuse an ID.
    # Include pre-policy mappings. Only decode candidates from this store.
    matches = tx.db.scalars(
        text("""SELECT ref FROM kino_ops.entries
        WHERE store_id=:s AND kind='external-link'
        AND ref #>> '{data,1,number}'=:number AND ref #>> '{data,1,channel}'=:channel"""),
        dict(s=tx.store, number=source.number, channel=source.channel),
    )
    if any(loads(row, tx.store) != source for row in matches):
        raise BusinessRejected("CONFLICT")
    marker = tx.load(tx.store, "external-cancel", _identity(source))
    if marker is not None and marker != source:
        raise BusinessRejected("CONFLICT")
    return marker is not None


@dataclass(frozen=True)
class StoreAdapters:
    ops: Operations
    allow: Callable[[StoreContext, str, object], bool] | None = None
    verify: Callable[[UUID, object], VerifiedOrder] | None = None
    current: Callable[[UUID, UUID], VerifiedOrder] | None = None
    bind: Callable[[UUID, str, UUID], Endpoint] | None = None
    verify_cancel: Callable[[UUID, object], links.Source] | None = None

    def _review(self, tx, source):
        link = tx.load(tx.store, "external-link", source)
        if link is None:
            return CancellationReview(None, "block")
        if (
            type(link) is not links.Link
            or link.source != source
            or tx.load(tx.store, "external-order", link.order) != source
        ):
            raise PermissionError
        try:
            current = self.ops._current(tx, link.order)
        except BusinessRejected:
            current = None
        if current is None or current.sale.bill.order_day != source.day:
            return CancellationReview(link.order, "review")
        ticket = current.ticket
        if current.sale.order.cancelled:
            action = "already_cancelled"
        elif ticket.actual is not None:
            action = "waste_refund"
        elif ticket.state == "waiting":
            action = "owner"
        else:
            # Timer expiry alone does not prove employee completion.
            action = "stop_kitchen"
        return CancellationReview(link.order, action)

    def cancellation(self, raw: object) -> CancellationReview:
        """Pin a verified terminal fact even if it arrives before the original."""
        store = self.ops.store
        source = _approved(self.verify_cancel, store, raw)
        if type(source) is not links.Source or source.store != store:
            raise PermissionError
        with self.ops._open() as (ctx, tx):
            self._authorize(ctx, "external.cancel", source)
            seen = _check_source(tx, source)
            result = self._review(tx, source)
            if not seen:
                tx.save(store, "external-cancel", _identity(source), source)
                tx.audit("external.cancel", "observed")
            return result

    def pending_cancellations(self) -> tuple[CancellationReview, ...]:
        """Re-evaluate the required staff action against the current locked ticket."""
        with self.ops._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
            self._authorize(ctx, "external.cancel.list", tx.store)
            pending = []
            for key, value in tx.db.execute(
                text("""SELECT ref,value FROM kino_ops.entries
                WHERE store_id=:s AND kind='external-cancel' ORDER BY ref"""),
                dict(s=tx.store),
            ):
                source = loads(value, tx.store)
                if type(source) is not links.Source or loads(key, tx.store) != _identity(source):
                    raise PermissionError
                self._authorize(ctx, "external.cancel", source)
                item = self._review(tx, source)
                if item.action not in ("already_cancelled", "block"):
                    pending.append(item)
            return tuple(pending)

    def _authorize(self, ctx, action, subject):
        if _approved(self.allow, ctx, action, subject) is not True:
            raise PermissionError

    def receive(self, raw: object, key: str, *, reprint: bool = False) -> links.Link:
        if self.allow is None or self.verify is None or self.current is None:
            raise PermissionError
        validate_key(key)
        if type(reprint) is not bool:
            raise ValueError("invalid observation")
        store = self.ops.store
        observed = _approved(self.verify, store, raw)
        if type(observed) is not VerifiedOrder or observed.link.source.store != store:
            raise PermissionError
        link = observed.link
        with self.ops._open() as (ctx, tx):
            self._authorize(ctx, "external.receive", observed)
            if _check_source(tx, link.source):
                raise BusinessRejected("CANCELLED")
            _original(tx, link)
        current = _approved(self.current, store, link.order)
        if type(current) is not VerifiedOrder or current != observed:
            raise BusinessRejected("UNCONFIRMED")
        with self.ops._open() as (ctx, tx):
            self._authorize(ctx, "external.receive", observed)
            if _check_source(tx, link.source):
                raise BusinessRejected("CANCELLED")
            _original(tx, link)
            previous = tx.load(store, "external-responsibility", link.order)
            responsibility = (observed.kind, observed.owner)
            if previous is not None and previous != responsibility:
                raise BusinessRejected("CONFLICT")
            tx.settings["confirmed"] = (current.link,)
            result = links.receive(tx, link.source, link.version, key, reprint=reprint)
            if result != link:
                raise PermissionError
            tx.save(store, "external-responsibility", link.order, responsibility)
            return result

    def routes(self, route) -> tuple:
        """Inject the server's Route constructor; the relay owns attempt limits and leases."""
        if self.allow is None or self.bind is None:
            return ()
        active = []
        if self.current is not None:
            active.append(("order.ready", "external_ready"))
        if self.ops.can_issue is not None:
            active.append(("receipt.print", "receipt_bridge"))
        return tuple(
            route(
                topic,
                consumer,
                partial(self._deliver, topic, False),
                partial(self._deliver, topic, True),
            )
            for topic, consumer in active
        )

    def _read(self, ctx, tx, signal):
        store, entity = tx.store, signal.entity
        if not tx.db.scalar(
            text("""
            SELECT 1 FROM kino_ops.signals WHERE store_id=:s AND signal_id=:id
            AND topic=:topic AND entity=:entity AND version=:version AND NOT retired
        """),
            dict(s=store, id=signal.id, topic=signal.topic, entity=entity, version=signal.version),
        ):
            raise PermissionError
        if signal.topic == "receipt.print":
            slip = tx.load(store, "slip", entity)
            if (
                type(slip) is not Slip
                or (slip.store, slip.id, slip.content.version) != (store, entity, signal.version)
                or slip.status != "unknown"
                or _approved(self.ops.can_issue, ctx) is not True
            ):
                raise PermissionError
            return "bridge", None
        source = tx.load(store, "external-order", entity)
        responsibility = tx.load(store, "external-responsibility", entity)
        ticket = tx.load(store, "ticket", entity)
        if (
            source is None
            or responsibility is None
            or ticket is None
            or (ticket.store, ticket.order, ticket.revision) != (store, entity, signal.version)
            or ticket.notice != "queued"
            or ticket.state not in ("baking", "done")
        ):
            raise PermissionError
        order = VerifiedOrder(links.Link(source, entity, signal.version), *responsibility)
        if _check_source(tx, source):
            raise PermissionError
        _original(tx, order.link)
        tx.settings["confirmed"] = (order.link,)
        if links.resolve_in(tx, store, source) != order.link:
            raise PermissionError
        return order.destination, order

    def _reserve(self, signal, lookup):
        store = self.ops.store
        with self.ops._open() as (ctx, tx):
            destination, order = self._read(ctx, tx, signal)
        # Fetch fresh responsibility and the approved SDK binding outside either transaction.
        if order is not None:
            current = _approved(self.current, store, signal.entity)
            if type(current) is not VerifiedOrder or current != order:
                raise PermissionError
        endpoint = _approved(self.bind, store, destination, signal.entity)
        if (
            type(endpoint) is not Endpoint
            or type(endpoint.id) is not UUID
            or (endpoint.store, endpoint.destination) != (store, destination)
            or not callable(endpoint.send)
            or not callable(endpoint.check)
        ):
            raise PermissionError
        source = order.link.source if order is not None and destination != "agency" else None
        job = Dispatch(
            store, signal.id, signal.entity, signal.version, destination, endpoint.id, source
        )
        with self.ops._open() as (ctx, tx):
            if self._read(ctx, tx, signal) != (destination, order):
                raise PermissionError
            self._authorize(ctx, signal.topic, job)
            identity = (signal.topic, signal.entity)
            pinned = (job.key, job.version, job.destination, job.endpoint, job.source)
            prior = tx.load(store, "dispatch-target", identity)
            if prior is None:
                if lookup:
                    raise PermissionError
                tx.save(store, "dispatch-target", identity, pinned)
                tx.audit(signal.topic, "reserved", str(job.key))
            elif prior != pinned or (destination == "bridge" and not lookup):
                raise PermissionError
        return endpoint, job

    def _deliver(self, topic, lookup, signal) -> str:
        if (
            signal.topic != topic
            or signal.store != self.ops.store
            or type(signal.id) is not UUID
            or type(signal.entity) is not UUID
            or type(signal.version) is not int
            or signal.version < 1
        ):
            return "manual"
        try:
            endpoint, job = self._reserve(signal, lookup)
        except (PermissionError, AccessError, BusinessRejected, ValueError):
            return "manual"
        return endpoint.invoke(job, lookup=lookup)
