"""SIM-25 local device drill. No push provider or network calls."""

from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from restaurant.shared.clock import to_utc
from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows.rehearsal import execute


@dataclass(frozen=True)
class Push:
    store: UUID
    ref: UUID
    version: int
    device: UUID
    consent: int

    def __post_init__(self):
        if any(type(v) is not int or v < 1 for v in (self.version, self.consent)):
            raise ValueError("invalid version")


@dataclass(frozen=True)
class Delivery:
    store: UUID
    push: Push
    sent: datetime
    received: datetime | None = None


def _progress(session, command, key, *, receipt):
    if session.actor != command.device:
        raise PermissionError

    def transition(tx, cmd):
        endpoint = (cmd.store, cmd.device)
        # The simulator injects a new consent generation for every re-enrolment.
        grant = tx.settings["consent"].get(endpoint)
        if type(grant) is not int or grant != cmd.consent:
            raise PermissionError
        row = tx.load(cmd.store, "booking", cmd.ref)
        if row and (row.store, row.ref) != (cmd.store, cmd.ref):
            raise PermissionError
        if not row or row.version != cmd.version or not row.released or row.due is None:
            raise BusinessRejected("STALE")
        if endpoint not in tx.settings["online"]:
            raise BusinessRejected("OFFLINE")
        identity = (cmd.ref, cmd.version, cmd.device)
        prior = tx.load(cmd.store, "booking-push", identity)
        if prior and (prior.store != cmd.store or prior.push != cmd):
            raise PermissionError
        now = to_utc(tx.now)
        if receipt:
            if not prior:
                raise BusinessRejected("NOT_SENT")
            if prior.received is not None:
                return prior
            if now < prior.sent:
                raise BusinessRejected("CLOCK")
            result = replace(prior, received=now)
        elif prior:
            return prior
        else:
            result = Delivery(cmd.store, cmd, now)
        tx.save(cmd.store, "booking-push", identity, result)
        return result

    return execute(
        session, "sim.push.ack" if receipt else "sim.push.send", command, key, transition
    )


def dispatch(session, command: Push, key: str) -> Delivery:
    return _progress(session, command, key, receipt=False)


def acknowledge(session, command: Push, key: str) -> Delivery:
    return _progress(session, command, key, receipt=True)
