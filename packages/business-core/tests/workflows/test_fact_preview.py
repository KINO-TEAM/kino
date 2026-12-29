"""Local examples for the Host review. No Agent, contract generator or database."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from restaurant.workflows.fact_preview import (
    Anchor,
    Question,
    Reading,
    Snapshot,
    applicable,
    assemble,
)

ROOT = Path(__file__).resolve().parents[4]
CASES = {
    row["case"]: row
    for row in json.loads((ROOT / "tests/fixtures/domain-context/review.json").read_text())
}
NOW = datetime(2026, 12, 26, 9, 6, 10, tzinfo=UTC)
A = UUID(CASES["selected-42"]["response"]["order_id"])
B = UUID(CASES["accepted-43"]["response"]["order_id"])
REF = UUID(CASES["accepted-43"]["request"]["target"]["acceptance_ref"])
ALL = frozenset(("order", "kitchen", "notice", "collection", "reservation", "handoff"))


class Fake:
    def __init__(self, case="selected-42"):
        self.request = CASES[case]["request"]
        self.q = Question(
            uuid4(), uuid4(), uuid4(), uuid4(), uuid4(), 7, UUID(self.request["request_id"]), A, 3
        )
        self.anchor = Anchor(self.q, REF, B, 1, NOW + timedelta(seconds=30))
        self.rights = frozenset({"kitchen"}) if case == "denied" else ALL
        self.sources = {
            "order": Reading(1, 1, NOW, 43),
            "kitchen": Reading(3, 7, NOW, None),
            "notice": Reading(3, 2, NOW - timedelta(seconds=6), "received"),
            "collection": Reading(3, 4, NOW, (20000, 5000)),
        }
        if case == "extension":
            self.sources["kitchen"] = Reading(3, 6, NOW, ("due_at", NOW + timedelta(seconds=110)))
        if case == "lost":
            self.sources["notice"] = Reading(3, 1, NOW, "unknown")
        self.reads = []
        self.more = None

    def read(self, store, order, include):
        self.reads.append((store, order, include))
        if store != self.q.store or order not in (A, B):
            return None
        sources = self.more if self.more is not None and len(self.reads) > 1 else self.sources
        return Snapshot(
            store, order, 3 if order == A else 1, {d: sources[d] for d in include if d in sources}
        )

    def run(self, **changes):
        args = dict(
            request=self.request,
            q=self.q,
            rights=self.rights,
            now=NOW,
            read=self.read,
            anchor=self.anchor,
        )
        return assemble(**(args | changes))


@pytest.mark.parametrize("name", CASES)
def test_handoff(name):
    f = Fake(name)
    assert f.run() == CASES[name]["response"]
    if name == "denied":
        assert not f.reads
    else:
        assert f.reads == [
            (f.q.store, B if name == "accepted-43" else A, tuple(f.request["include"]))
        ]


def test_anchor_cannot_be_moved_to_another_question_or_device():
    f = Fake("accepted-43")
    for field in ("session", "store", "actor", "device", "request_id", "window"):
        assert (
            f.run(anchor=replace(f.anchor, question=replace(f.q, **{field: uuid4()})))["outcome"]
            == "denied"
        )
    assert f.run(anchor=None)["outcome"] == "denied"
    assert f.run(now=f.anchor.expires)["outcome"] == "stale"
    assert not f.reads
    assert f.run()["order_id"] == str(B)


def test_denials_and_late_result_have_no_partial_leaks():
    f = Fake()
    denied = {
        "schema": f.request["schema"],
        "request_id": f.request["request_id"],
        "outcome": "denied",
    }
    assert f.run(rights=frozenset({"kitchen"})) == denied
    assert not f.reads
    assert f.run(read=lambda *_: None) == denied
    assert f.run(read=lambda *_: Snapshot(uuid4(), A, 3, {})) == denied
    assert f.run(read=lambda *_: Snapshot(f.q.store, B, 3, {})) == denied
    assert f.run(q=replace(f.q, selected=B)) == denied
    assert f.run(q=replace(f.q, revision=4))["outcome"] == "stale"
    assert f.run(read=lambda *_: Snapshot(f.q.store, A, 4, {}))["outcome"] == "stale"
    result = f.run()
    assert applicable(f.request, result, f.q, f.q, ALL)
    for changed in (
        replace(f.q, sheet=8),
        replace(f.q, device=uuid4()),
        replace(f.q, selected=B),
        replace(f.q, session=uuid4()),
        replace(f.q, revision=4),
    ):
        assert not applicable(f.request, result, f.q, changed, ALL)
    assert not applicable(f.request, result, f.q, f.q, frozenset())
    assert not applicable(f.request, denied, f.q, f.q, ALL)


def test_revision_lag_retries_once_with_new_snapshot():
    f = Fake()
    f.sources["kitchen"] = Reading(2, 123, NOW, ("actual_at", NOW))
    result = f.run()
    assert len(f.reads) == 2
    assert result["facts"][0]["reason"] == "revision_lag"
    assert result["facts"][0]["value"] is None
    assert result["facts"][1]["value"] == "received"
    f.reads.clear()
    f.more = {"kitchen": Reading(3, 5, NOW, ("actual_at", NOW))}
    again = f.run()
    assert len(f.reads) == 2
    assert again["facts"][0]["basis"] == "confirmed"
    assert again["facts"][1]["reason"] == "source_unavailable"


def test_reference_mixing_and_untrusted_fields():
    f = Fake()
    for changes in (
        {"store": "extra"},
        {"schema": "other"},
        {"include": ["order"] * 2},
        {"target": f.request["target"] | {"acceptance_ref": str(REF)}},
        {"target": f.request["target"] | {"expected_revision": True}},
        {"include": ["memo"]},
        {"include": []},
        {"include": [{}]},
    ):
        with pytest.raises(ValueError):
            f.run(request=f.request | changes)
    assert not f.reads
    f.sources["notice"] = Reading(3, 2, NOW, {"memo": "private example"})
    assert "private example" not in str(f.run())
    f.sources.clear()
    assert f.run()["outcome"] == "unavailable"


def test_collection_never_infers_zero_or_unpaid_on_missing_source():
    f = Fake("balance")
    for value in (None, (100, -2), (100, 200), (True, 0), "prepaid"):
        f.sources["collection"] = Reading(3, 2, NOW, value)
        assert f.run()["outcome"] == "unavailable"
    f.sources["collection"] = Reading(3, 2, NOW, "not_required")
    row = f.run()["facts"][0]
    assert row["basis"] == "not_applicable" and row["value"] is None


def test_recheck_target_and_permissions_at_delivery():
    f = Fake()
    row = f.run()
    for forged in (
        {"order_id": str(B)},
        {"order_revision": 4},
        {"facts": row["facts"][:1]},
        {"facts": [*row["facts"], {"domain": "collection"}]},
    ):
        assert not applicable(f.request, row | forged, f.q, f.q, ALL)
    g = Fake("accepted-43")
    latest = g.run()
    assert applicable(g.request, latest, g.q, g.q, ALL, anchor=g.anchor, now=NOW)
    assert not applicable(g.request, latest, g.q, g.q, ALL, anchor=g.anchor, now=g.anchor.expires)
    assert not applicable(
        g.request, latest, g.q, g.q, ALL, anchor=replace(g.anchor, order=A), now=NOW
    )


def test_no_receipt_is_inferred_from_a_notification_or_malformed_time():
    f = Fake("lost")
    assert f.run()["facts"][0]["reason"] == "unconfirmed_delivery"
    f.sources["notice"] = Reading(3, 2, NOW + timedelta(seconds=1), "received")
    assert f.run()["outcome"] == "unavailable"
    f.sources["notice"] = Reading(3, 2, NOW.replace(tzinfo=None), "received")
    assert f.run()["outcome"] == "unavailable"


def test_bounded_retry_and_missing_reservation():
    f = Fake()
    f.sources["handoff"] = Reading(3, 2, NOW, "not_required")
    answer = f.run(request=f.request | {"include": ["handoff", "reservation"]})
    assert answer["outcome"] == "partial"
    assert [r["reason"] for r in answer["facts"]] == ["not_required", "source_unavailable"]

    def failed(*args):
        raise TimeoutError("no detail should escape")

    assert f.run(read=failed) == {
        "schema": "domain-evidence.v1",
        "request_id": str(f.q.request_id),
        "outcome": "unavailable",
    }
