"""FACT-01 internal read rehearsal. No transport registration or shared model changes."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

SCHEMA = "domain-evidence.v1"
SOURCES = {
    "order": "order",
    "kitchen": "ticket",
    "collection": "ledger",
    "handoff": "dispatch",
    "reservation": "reservation",
    "notice": "ready_delivery",
}


@dataclass(frozen=True)
class Question:
    """Server-bound identifiers at question time. Never read from model input."""

    store: UUID
    actor: UUID
    session: UUID
    device: UUID
    window: UUID
    sheet: int
    request_id: UUID
    selected: UUID | None
    revision: int | None


@dataclass(frozen=True)
class Anchor:
    question: Question
    ref: UUID
    order: UUID
    revision: int
    expires: datetime


@dataclass(frozen=True)
class Reading:
    revision: int
    version: int
    observed: datetime
    value: object


@dataclass(frozen=True)
class Snapshot:
    store: UUID
    order: UUID
    revision: int
    sources: Mapping[str, Reading]


Reader = Callable[[UUID, UUID, tuple[str, ...]], Snapshot | None]


def _positive(value):
    return type(value) is int and 0 < value <= 2**53 - 1


def _utc(value):
    return isinstance(value, datetime) and value.utcoffset() == timedelta(0)


def _time(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _id(value):
    if type(value) is str and len(value) == 36:
        try:
            parsed = UUID(value)
            if str(parsed) == value:
                return parsed
        except ValueError:
            pass
    raise ValueError("Invalid identifier")


def _fields(request):
    if (
        type(request) is not dict
        or set(request) != {"schema", "request_id", "target", "include"}
        or request["schema"] != SCHEMA
    ):
        raise ValueError("Invalid envelope")
    _id(request["request_id"])
    include = request["include"]
    if (
        type(include) is not list
        or not 1 <= len(include) <= len(SOURCES)
        or any(type(d) is not str or d not in SOURCES for d in include)
        or len(set(include)) != len(include)
    ):
        raise ValueError("Invalid scope")
    t = request["target"]
    if type(t) is dict:
        if t.get("kind") == "selected" and set(t) == {"kind", "order_id", "expected_revision"}:
            _id(t["order_id"])
            if _positive(t["expected_revision"]):
                return tuple(include)
        if t.get("kind") == "latest_accepted" and set(t) == {"kind", "acceptance_ref"}:
            _id(t["acceptance_ref"])
            return tuple(include)
    raise ValueError("Invalid target")


def _project(domain, row):
    # Map only whitelisted primitives. Never forward a source object or user text.
    v = row.value
    if domain == "order" and _positive(v):
        return "confirmed", v, None
    if domain == "kitchen":
        if v is None:
            return "unknown", None, "no_staff_confirmation"
        if type(v) is tuple and len(v) == 2 and _utc(v[1]):
            kind, at = v
            if kind == "due_at":
                return "estimated", {"due_at": _time(at)}, None
            if kind == "actual_at" and at <= row.observed:
                return "confirmed", {"actual_at": _time(at)}, None
    if domain == "collection" and type(v) is tuple and len(v) == 2:
        total, paid = v
        if _positive(total) and type(paid) is int and 0 <= paid <= total:
            return "calculated", {"remaining_krw": total - paid}, None
    if type(v) is str:
        if domain in ("notice", "handoff") and v == "unknown":
            return "unknown", None, "unconfirmed_delivery"
        if v == "not_required" and domain in ("collection", "handoff", "reservation", "notice"):
            return "not_applicable", None, "not_required"
        if v in {
            "notice": ("received",),
            "handoff": ("assigned", "handed_over"),
            "reservation": ("reserved",),
        }.get(domain, ()):
            return "confirmed", v, None
    return "unknown", None, "source_unavailable"


def _fact(domain, snap, now):
    fact = dict(
        domain=domain,
        source=SOURCES[domain],
        source_version=None,
        order_revision=snap.revision,
        observed_at=None,
        basis="unknown",
        value=None,
    )
    row = snap.sources.get(domain)
    if not isinstance(row, Reading) or not _positive(row.revision):
        return fact | {"reason": "source_unavailable"}
    if row.revision != snap.revision:
        return fact | {"reason": "revision_lag"}
    if not _positive(row.version) or not _utc(row.observed) or row.observed > now:
        return fact | {"reason": "source_unavailable"}
    basis, value, reason = _project(domain, row)
    if reason == "source_unavailable":
        return fact | {"reason": reason}
    fact.update(
        source_version=row.version, observed_at=_time(row.observed), basis=basis, value=value
    )
    if reason:
        fact["reason"] = reason
    return fact


def assemble(
    *,
    request: dict,
    q: Question,
    rights: frozenset[str],
    now: datetime,
    read: Reader,
    anchor: Anchor | None = None,
) -> dict:
    """The caller supplies freshly authorized rights and a store-scoped snapshot reader."""
    include = _fields(request)
    if not _utc(now):
        raise ValueError("UTC required")

    def reply(outcome):
        return dict(schema=SCHEMA, request_id=str(q.request_id), outcome=outcome)

    if request["request_id"] != str(q.request_id) or not rights.issuperset(include):
        return reply("denied")
    target = request["target"]
    if target["kind"] == "selected":
        if not q.selected or _id(target["order_id"]) != q.selected:
            return reply("denied")
        if target["expected_revision"] != q.revision:
            return reply("stale")
        order, revision = q.selected, q.revision
    else:
        if not anchor or anchor.question != q or anchor.ref != _id(target["acceptance_ref"]):
            return reply("denied")
        if not _utc(anchor.expires) or now >= anchor.expires:
            return reply("stale")
        order, revision = anchor.order, anchor.revision
    if not _positive(revision):
        return reply("unavailable")
    for attempt in range(2):
        try:
            snap = read(q.store, order, include)
        except OSError:
            return reply("unavailable")
        if snap is None or (snap.store, snap.order) != (q.store, order):
            return reply("denied")
        if not _positive(snap.revision) or snap.revision != revision:
            return reply("stale")
        facts = [_fact(d, snap, now) for d in include]
        if not attempt and any(f.get("reason") == "revision_lag" for f in facts):
            continue
        if all(f.get("reason") == "source_unavailable" for f in facts):
            return reply("unavailable")
        partial = any(f["basis"] == "unknown" for f in facts)
        return reply("partial" if partial else "ok") | dict(
            order_id=str(order), order_revision=revision, as_of=_time(now), facts=facts
        )
    raise AssertionError("Unreachable")


def applicable(
    request,
    result,
    asked: Question,
    current: Question,
    rights: frozenset[str],
    *,
    anchor: Anchor | None = None,
    now: datetime | None = None,
):
    """Only for local assemble() results. This grants no authority for later writes."""
    include = _fields(request)
    if not (
        asked == current
        and rights.issuperset(include)
        and request["request_id"] == result.get("request_id") == str(asked.request_id)
        and result.get("schema") == SCHEMA
        and result.get("outcome") in ("ok", "partial")
    ):
        return False
    target = request["target"]
    if target["kind"] == "selected":
        order, rev = asked.selected, asked.revision
        if target["order_id"] != str(order) or target["expected_revision"] != rev:
            return False
    else:
        if (
            not anchor
            or anchor.question != asked
            or str(anchor.ref) != target["acceptance_ref"]
            or not _utc(now)
            or not _utc(anchor.expires)
            or now >= anchor.expires
        ):
            return False
        order, rev = anchor.order, anchor.revision
    rows = result.get("facts")
    return (
        result.get("order_id") == str(order)
        and result.get("order_revision") == rev
        and _positive(rev)
        and type(rows) is list
        and len(rows) == len(include)
        and all(
            type(row) is dict
            and row.get("domain") == domain
            and row.get("order_revision") == rev
            and row.get("source") == SOURCES[domain]
            for domain, row in zip(include, rows, strict=True)
        )
    )
