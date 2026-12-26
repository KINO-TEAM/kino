"""R1 synthetic mapping from a trusted current snapshot, never a platform order writer."""

import re
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key


@dataclass(frozen=True)
class Source:
    store: UUID
    channel: str
    number: str
    shop: UUID
    day: date

    def __post_init__(self):
        if (
            type(self.store) is not UUID
            or type(self.shop) is not UUID
            or type(self.day) is not date
            or type(self.number) is not str
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", self.number)
            or self.channel not in ("baemin", "coupang_eats", "yogiyo", "ddangyo")
        ):
            raise ValueError("unverified source")


@dataclass(frozen=True)
class Link:
    source: Source
    order: UUID
    version: int
    cancelled: bool = False

    def __post_init__(self):
        if (
            type(self.source) is not Source
            or type(self.order) is not UUID
            or type(self.version) is not int
            or self.version < 1
            or type(self.cancelled) is not bool
        ):
            raise ValueError("invalid mapping")


def _current(tx, source):
    # The host refreshes this snapshot before recovery, independently of the inbox.
    rows = [r for r in tx.settings["confirmed"] if r.source.store == source.store]
    matches = [r for r in rows if r.source == source]
    if len(matches) != 1 or matches[0].cancelled:
        raise BusinessRejected("UNCONFIRMED")
    row = matches[0]
    if any(r.order == row.order and r.source != source for r in rows):
        raise BusinessRejected("CONFLICT")
    return row


def _match(tx, source):
    current = _current(tx, source)
    old = tx.load(source.store, "external-link", source)
    reverse = tx.load(source.store, "external-order", current.order)
    if old is None and reverse is None:
        return current, None
    if (
        old is None
        or old.source != source
        or old.order != current.order
        or reverse != source
        or old.version > current.version
    ):
        raise BusinessRejected("CONFLICT")
    return current, old


def resolve(session, source: Source) -> Link:
    if session.store != source.store:
        raise PermissionError
    with session.transaction(session.store, session.actor, "sim.link.lookup") as tx:
        return resolve_in(tx, session.store, source)


def resolve_in(tx, store: UUID, source: Source) -> Link:
    """Use within an already authorized workflow transaction."""
    if store != source.store:
        raise PermissionError
    current, old = _match(tx, source)
    if current != old:
        raise BusinessRejected("REFRESH")
    return current


def receive(session, source: Source, version: int, key: str, *, reprint: bool = False) -> Link:
    """Only an exact match to the confirmed synthetic order can register a ticket."""
    if session.store != source.store:
        raise PermissionError
    if type(version) is not int or version < 1 or type(reprint) is not bool:
        raise ValueError("invalid observation")
    validate_key(key)
    scope = (session.store, session.actor, "sim.link.receive", key)
    command = (source, version, reprint)
    with session.transaction(*scope[:3]) as tx:
        prior = tx.prior(scope)
        if prior and prior[0] != command:
            raise KeyReused
        if prior and prior[1] is not None:
            # A receipt proves the original operation only. resolve() checks current eligibility.
            saved = prior[1]
            if saved.source != source or saved.version != version:
                raise PermissionError
            return saved
        try:
            row, old = _match(tx, source)
            if row.version != version or (reprint and old != row):
                raise BusinessRejected("REFRESH")
        except BusinessRejected as exc:
            failure = exc
            tx.record(scope, command, None, exc.code)
        else:
            if old is None:
                tx.enqueue(row)
            tx.save(source.store, "external-link", source, row)
            tx.save(source.store, "external-order", row.order, source)
            tx.record(scope, command, row, "accepted")
            return row
    raise failure
