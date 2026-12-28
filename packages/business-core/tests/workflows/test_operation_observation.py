"""No database emulation. Exercise the input and decision boundaries in isolation."""

from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

import pytest
from restaurant.access.public import Role
from restaurant.workflows.operation_closing import ClosingTarget, PinEvidence, require_pin
from restaurant.workflows.operation_observation import ManualClosing, summarize
from restaurant.workflows.operation_pressure import pressure

A, B, ACTOR, SESSION = (UUID(int=i) for i in range(1, 5))
NOW = datetime(2026, 12, 27, 8, tzinfo=UTC)
DAY = NOW.date()
GAP = timedelta(minutes=2)
TARGET = ClosingTarget(A, ACTOR, SESSION, DAY, time(5))
PROOF = PinEvidence(TARGET, NOW, NOW + GAP)


def test_pin_requires_exact_live_owner_scope_and_a_verified_receipt():
    require_pin(Role.OWNER, TARGET, PROOF, NOW)
    for invalid in (
        True,
        None,
        replace(PROOF, verified_at=NOW + GAP),
        replace(PROOF, expires_at=NOW),
        *(
            replace(PROOF, target=replace(TARGET, **change))
            for change in [
                dict(store=B),
                dict(actor=B),
                dict(session=B),
                dict(day=date(2026, 12, 26)),
                dict(cutoff=time(4)),
            ]
        ),
    ):
        with pytest.raises(PermissionError):
            require_pin(Role.OWNER, TARGET, invalid, NOW)
    with pytest.raises(PermissionError):
        require_pin(Role.STAFF, TARGET, PROOF, NOW)


def test_only_verified_manual_sequence_and_distinct_days_count():
    steps = ("open_worksheet", "enter_total", "enter_total", "back_to_ledger")
    row = ManualClosing(A, SESSION, DAY, steps, True)
    assert row.valid(A)
    for invalid in (
        replace(row, store=B),
        replace(row, manual=False),
        replace(row, success=1),
        replace(row, steps=steps + ("memo",)),
    ):
        assert not invalid.valid(A)
    assert summarize([]).rate is None
    days = [(DAY - timedelta(days=i), i < 8) for i in range(10)]
    assert not summarize(days[:4] * 2).candidate
    summary = summarize(days + [(DAY, False)])
    assert (summary.days, summary.successes, summary.duplicates) == (10, 8, 1)
    assert summary.candidate and summary.rate == 0.8
    assert not summarize(days + [(DAY - timedelta(days=10), False)]).candidate


def test_load_needs_continuous_samples_and_expires_at_gap():
    prior = None
    gap = timedelta(seconds=10)
    for second in range(0, 601, 5):
        at = NOW + timedelta(seconds=second)
        sample = pressure(at, gap, prior, 2, 1, 3, timedelta(minutes=40))
        assert sample.level == "busy"
        assert sample.suggest(at, enabled=True, rejected=False) == (
            "consider_pause" if second == 600 else "extend"
        )
        prior = sample.continuity
    assert sample.suggest(at, enabled=True, rejected=True) is None
    assert sample.suggest(at, enabled=False, rejected=False) is None
    assert sample.suggest(at + gap, enabled=True, rejected=False) is None
    assert pressure(at + gap, gap, prior, 6, 0, 0, GAP).busy_for == timedelta()
    assert pressure(at + GAP * 2, GAP, prior, 6, 0, 0, GAP).busy_for == timedelta()
    assert pressure(NOW, GAP, prior, 6, 0, 0, GAP) is None
    assert pressure(at, GAP, prior, 2, 0, 0, GAP).level == "light"
    assert pressure(at, GAP, prior, 2, 3, 0, GAP).level == "normal"


def test_independent_totals_must_match_every_approved_basis():
    from restaurant.shared.money import Money
    from restaurant.workflows.operation_closing import SourceTotal

    source = SourceTotal(
        B,
        A,
        DAY,
        time(5),
        "csv",
        "pos",
        "order_total",
        "no_discount",
        "no_cancellation",
        Money.won(200),
    )
    assert source.matches(TARGET) and replace(source, format="xlsx").matches(TARGET)
    for change in (
        dict(format="xlsm"),
        dict(channel="other"),
        dict(basis="settlement"),
        dict(store=B),
        dict(day=DAY - timedelta(days=1)),
        dict(cutoff=time(4)),
        dict(discounts="unknown"),
        dict(cancellations="unknown"),
        dict(total=True),
    ):
        assert not replace(source, **change).matches(TARGET)


def test_timer_evidence_separates_queued_packing_from_staff_completion():
    from restaurant.kitchen.public import Ticket
    from restaurant.workflows.operation_pressure import _stage

    ticket = Ticket(A, B, 2, "baking", due=int(NOW.timestamp()), revision=1)
    assert _stage(ticket, NOW) is None
    for notice in ("queued", "sent"):
        assert _stage(replace(ticket, notice=notice), NOW) == "estimated_packing"
        assert _stage(replace(ticket, notice=notice), NOW - GAP) is None
    assert _stage(replace(ticket, notice="unknown"), NOW) is None
    assert _stage(replace(ticket, state="done", actual=123), NOW) is None


def test_badly_scoped_or_corrupt_recovery_receipt_is_rejected():
    from restaurant.workflows.operation_observation import _decode_receipts

    data = (A, SESSION, 2, NOW + GAP)
    assert _decode_receipts(A, ((SESSION, data, True),))[SESSION].applied
    with pytest.raises(PermissionError):
        _decode_receipts(B, ((SESSION, data, True),))
    with pytest.raises(PermissionError):
        _decode_receipts(A, ((B, data, True),))
    with pytest.raises(ValueError):
        _decode_receipts(A, ((SESSION, data, "yes"),))
    with pytest.raises(ValueError):
        _decode_receipts(A, ((SESSION, data, True), (SESSION, data, False)))


def test_trace_book_round_trips_only_codec_values_and_forgets_backups():
    """Exercise the value adapter only. PostgreSQL behavior is covered separately."""
    import json
    from types import SimpleNamespace

    from restaurant.workflows.operation_codec import dumps, loads
    from restaurant.workflows.operation_observation import _TracePort
    from restaurant.workflows.trace_lifetime import TraceBook

    values = {}
    history = []

    def check(store, actor):
        assert (store, actor) == (A, ACTOR)

    def save(store, kind, ref, value):
        assert store == ref == A
        values[kind] = dumps(value)

    def load(store, kind, ref):
        assert store == ref == A
        return loads(json.loads(values[kind]), store) if kind in values else None

    def reopen(now=NOW):
        port = _TracePort(
            SimpleNamespace(
                store=A,
                actor=ACTOR,
                now=now,
                check=check,
                save=save,
                load=load,
                audit=lambda *args: history.append(args),
            )
        )
        return TraceBook(port, 4)

    original = reopen()
    assert not original.collect(B, {"memo": "PRIVATE", "count": 2}, NOW + GAP)
    assert original.collect(SESSION, {"count": 1}, NOW + GAP)
    assert original.collect(B, {"count": 2}, NOW + 2 * GAP)
    original.backup()
    prior = values["trace-backup"]
    reopen().erase(B)
    values["trace-backup"] = prior
    del values["trace"]
    reopen().restore()
    assert reopen().replay() == 1
    assert reopen().results() == {SESSION: 1}
    assert reopen().replay() == 0
    assert reopen(NOW + GAP).results() == {}
    assert reopen().results() == {}
    assert history and "PRIVATE" not in repr((values, history))
