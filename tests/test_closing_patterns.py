from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from restaurant.workflows.trace_lifetime import TraceBook

from fixtures.atomic import Store
from fixtures.closing.field import STORE
from fixtures.closing.parallel import replay
from fixtures.closing.patterns import MANUAL, Closing, Proposals, Scope, summarize

USER, EVENT, PROPOSAL, TASK = (UUID(int=i) for i in range(10, 14))
DAY = date(2026, 1, 1)
scope = Scope(STORE, TASK, PROPOSAL)


class SmallDrill(Proposals):
    """Tiny cohorts for the historical protocol tests only."""

    def _qualifies(self, summary):
        return summary.successes >= 2


def evidence(db=None):
    if db is None:
        db = Store({(STORE, USER)}, datetime(2026, 1, 1, tzinfo=UTC))
    book = TraceBook(db.session(STORE, USER), 8)
    run = replay(STORE, confirmed=True)
    rows = []
    for n in range(4):
        key = UUID(int=100 + n)
        book.collect(key, {"count": len(run.manual.events)}, db.now + timedelta(hours=1))
        rows.append(Closing(STORE, key, DAY + timedelta(days=n), run.manual.events, n < 2))
    book.replay()
    return book, rows


def test_only_distinct_manual_days_with_visible_summaries_and_zero_denominator():
    book, rows = evidence()
    manual = rows[:3]
    summary = summarize(book, manual + [rows[0], replace(rows[3], manual=False)], confirmed=True)
    assert (summary.successes, summary.days, summary.rate) == (2, 3, 2 / 3)
    assert summary.excluded == {"duplicate": 1, "automatic": 1}
    book.withdraw()
    empty = summarize(book, manual, confirmed=True)
    assert empty.days == 0 and empty.rate is None and empty.excluded == {"unavailable": 3}
    with pytest.raises(PermissionError):
        summarize(book, manual, confirmed=False)
    with pytest.raises(PermissionError):
        summarize(book, [replace(rows[0], store=USER)], confirmed=True)


@pytest.mark.parametrize("answer", ["reject", "silent", "review"])
def test_peak_retains_required_alert_then_single_proposal_without_execution(answer):
    book, rows = evidence()
    p = SmallDrill(book, rows)
    assert p.show(scope, peak=True, confirmed=True) == ("required",)
    assert p.show(scope, peak=False, confirmed=True) == ("required", "proposal")
    p.reply(scope, answer)
    assert p.show(replace(scope, proposal=USER), peak=False, confirmed=True) == ("required",)
    with pytest.raises(PermissionError):
        p.correct(replace(scope, task=EVENT), "skip")
    p.correct(scope, "skip")
    assert p.responses[scope] == (answer, "skip")
    assert p.show(scope, peak=False, confirmed=True) == ("required",)
    with pytest.raises(ValueError):
        p.reply(scope, "execute")


def test_withdrawal_and_rejected_pattern_cannot_resurface_under_a_fresh_task():
    book, rows = evidence()
    p = SmallDrill(book, rows)
    p.show(scope, peak=False, confirmed=True)
    p.reply(scope, "reject")
    assert p.show(replace(scope, proposal=USER, task=EVENT), peak=False, confirmed=True) == (
        "required",
    )
    book.withdraw()
    assert SmallDrill(book, rows).show(scope, peak=False, confirmed=True) == ("required",)


def test_order_of_evidence_cannot_hide_conflicts_or_restore_a_withdrawn_response():
    book, rows = evidence()
    mixed = [rows[0], replace(rows[0], day=DAY + timedelta(days=1)), rows[1]]
    assert summarize(book, mixed, confirmed=True).excluded == {"conflict": 2}
    p = SmallDrill(book, rows)
    p.show(scope, peak=False, confirmed=True)
    p.reply(scope, "review")
    book.withdraw()
    with pytest.raises(PermissionError):
        p.correct(scope, "manual")
    assert not p.responses


def test_another_stores_backup_cannot_authorize_identical_manual_days():
    other = UUID(int=90)
    db = Store({(STORE, USER), (other, USER)}, datetime(2026, 1, 1, tzinfo=UTC))
    book, rows = evidence(db)
    book.backup()
    target = TraceBook(db.session(other, USER), 8)
    db.save(other, "trace-backup", other, db.load(STORE, "trace-backup", STORE))
    with pytest.raises(PermissionError):
        target.restore()
    copied = [replace(row, store=other) for row in rows]
    assert summarize(target, copied, confirmed=True).days == 0
    p = SmallDrill(target, copied)
    assert p.show(replace(scope, store=other), peak=False, confirmed=True) == ("required",)


def test_erased_evidence_stays_out_of_the_candidate_after_a_stale_restore():
    db = Store({(STORE, USER)}, datetime(2026, 1, 1, tzinfo=UTC))
    book, rows = evidence(db)
    p = SmallDrill(book, rows)
    assert p.show(scope, peak=False, confirmed=True) == ("required", "proposal")
    p.reply(scope, "review")
    book.backup()
    image = db.load(STORE, "trace-backup", STORE)
    book.erase(rows[0].event)
    db.save(STORE, "trace", STORE, {})
    db.save(STORE, "trace-backup", STORE, image)
    book.restore()
    assert not p.responses
    with pytest.raises(PermissionError):
        p.correct(scope, "manual")
    summary = summarize(book, rows, confirmed=True)
    assert (summary.successes, summary.days, summary.excluded) == (1, 3, {"unavailable": 1})
    assert SmallDrill(book, rows).show(scope, peak=False, confirmed=True) == ("required",)


def test_proposal_responses_cannot_follow_a_retargeted_session_with_the_same_refs():
    other = UUID(int=90)
    db = Store({(STORE, USER), (other, USER)}, datetime(2026, 1, 1, tzinfo=UTC))
    book, rows = evidence(db)
    p = SmallDrill(book, rows)
    assert p.show(scope, peak=False, confirmed=True) == ("required", "proposal")
    p.reply(scope, "review")
    target = TraceBook(db.session(other, USER), 8)
    for row in rows:
        assert target.collect(row.event, {"count": len(row.steps)}, db.now + timedelta(hours=1))
    target.replay()
    book.session.store = other
    with pytest.raises(PermissionError):
        p.correct(scope, "manual")


@pytest.mark.parametrize("defect", [{"steps": None}, {"steps": []}, {"day": "x"}, {"success": 1}])
def test_incomplete_record_does_not_abort_eligible_days(defect):
    book, rows = evidence()
    mixed = [*rows[:2], replace(rows[2], **defect)]
    summary = summarize(book, mixed, confirmed=True)
    assert (summary.successes, summary.days, summary.excluded) == (2, 2, {"incomplete": 1})
    p = SmallDrill(book, mixed)
    assert p.show(scope, peak=False, confirmed=True) == ("required", "proposal")
    with pytest.raises(ValueError):
        p.reply(scope, "execute")
    assert p.responses == {}


def test_default_policy_uses_distinct_days_and_respects_rejection_across_runs():
    db = Store({(STORE, USER)}, datetime(2026, 1, 1, tzinfo=UTC))
    book = TraceBook(db.session(STORE, USER), 12)
    rows = []
    for i in range(10):
        key = UUID(int=100 + i)
        book.collect(key, {"count": len(MANUAL)}, db.now + timedelta(days=10))
        rows.append(Closing(STORE, key, DAY - timedelta(days=i), MANUAL, i not in (4, 9)))
    book.replay()

    def show(n):
        p = Proposals(book, rows[:n])
        return p, p.show(scope, peak=False, confirmed=True)

    assert show(5)[1] == ("required",)
    assert show(6)[1] == ("required", "proposal")
    assert show(7)[1] == ("required", "proposal")
    assert show(10)[1] == ("required", "proposal")
    assert Proposals(
        book,
        rows[2:],
    ).show(scope, peak=False, confirmed=True) == ("required",)
    p, shown = show(10)
    p.reply(scope, "reject")
    db.now += timedelta(days=7, microseconds=-1)
    assert show(10)[1] == ("required",)
    db.now += timedelta(microseconds=1)
    assert show(10)[1] == ("required", "proposal")
    assert not db.events


def test_refusal_is_scoped_to_one_store_and_operator():
    other, second = UUID(int=500), UUID(int=501)
    db = Store({(STORE, USER), (STORE, second), (other, USER)}, datetime(2026, 1, 1, tzinfo=UTC))
    book, rows = evidence(db)
    p = SmallDrill(book, rows)
    assert p.show(scope, peak=False, confirmed=True) == ("required", "proposal")
    p.reply(scope, "reject")
    assert book.closing_suppressed()
    assert not TraceBook(db.session(other, USER), 8).closing_suppressed()
    assert not TraceBook(db.session(STORE, second), 8).closing_suppressed()
    db.grants.remove((STORE, USER))
    with pytest.raises(PermissionError):
        book.closing_suppressed()
