"""Simulated order responsibility and live channel mapping meet only in this workflow."""

from dataclasses import dataclass
from uuid import UUID

from restaurant.integrations.public import links, ready
from restaurant.kitchen.public import ReadyIntent, current_intent, reserve
from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows.rehearsal import execute


@dataclass(frozen=True)
class Fulfillment:
    """Host-injected responsibility for one current synthetic order revision."""

    store: UUID
    order: UUID
    revision: int
    kind: str
    owner: str
    source: links.Source | None


@dataclass(frozen=True)
class Request:
    store: UUID
    order: UUID
    revision: int
    ticket_version: int
    action: str
    attempt: int = 0

    def __post_init__(self):
        if (
            any(type(n) is not int or n < 1 for n in (self.revision, self.ticket_version))
            or type(self.attempt) is not int
            or not 0 <= self.attempt <= 4
            or self.action not in ("timer", "staff", "retry", "reconcile")
            or (self.action in ("timer", "staff")) != (self.attempt == 0)
        ):
            raise ValueError("invalid notice")


def _target(tx, route):
    app = None
    if route.source:
        link = links.resolve_in(tx, route.store, route.source)
        if link.order != route.order:
            raise BusinessRejected("MISMATCH")
        app = link.source.channel
    match route.kind, route.owner:
        case "delivery", "platform" if app:
            dest = app
        case "delivery", "store":
            dest = "agency"
        case "takeout", "customer":
            dest = app or "internal"
        case "dine_in", "customer" if not app:
            dest = "internal"
        case _:
            raise BusinessRejected("MANUAL")
    if dest != "internal" and (route.store, dest) not in tx.settings["enabled"]:
        raise BusinessRejected("UNSUPPORTED")
    return dest


def _transition(tx, cmd):
    identity = (cmd.store, cmd.order)
    route = tx.settings["routes"].get(identity)
    ticket = tx.settings["tickets"].get(identity)
    if not route or not ticket:
        raise BusinessRejected("MISSING")
    if any((item.store, item.order) != identity for item in (route, ticket)):
        raise PermissionError
    if (route.revision, ticket.version) != (cmd.revision, cmd.ticket_version):
        raise BusinessRejected("STALE")
    elapsed = (tx.now - tx.settings["origin"]).total_seconds()
    timer = ticket.state == "baking" and ticket.due is not None and elapsed >= ticket.due
    staff = ticket.state == "done" and ticket.actual is not None and 0 <= ticket.actual <= elapsed
    if (
        not (timer or staff)
        or (cmd.action == "timer" and not timer)
        or (cmd.action == "staff" and not staff)
    ):
        raise BusinessRejected("NOT_READY")
    dest = _target(tx, route)
    reserve(tx, ReadyIntent(*identity, dest), initial=cmd.attempt == 0)
    return ready.advance(tx, *identity, dest, cmd.action, cmd.attempt)


def _on_reject(tx, cmd, exc):
    if exc.code != "MANUAL" or not cmd.attempt:
        return
    prior = current_intent(tx, cmd.store, cmd.order)
    if prior:
        ready.hold_redirect(tx, cmd.store, cmd.order, prior.destination, cmd.action, cmd.attempt)


def notify(session, request: Request, key: str) -> ready.Delivery:
    return execute(session, "sim.ready", request, key, _transition, on_reject=_on_reject)
