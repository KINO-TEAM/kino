from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from restaurant.operations.kitchen_load import read_load
from restaurant.shared.idempotency import KeyReused
from restaurant.workflows.ticket import Ticket
from restaurant.workflows.trace_lifetime import TraceBook

from fixtures.atomic import Store

A, B, USER, ORDER, OTHER, REF, NEXT = (UUID(int=n) for n in range(1, 8))
NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)
UNTIL = NOW + timedelta(minutes=5)


def setup_book():
    db = Store({(A, USER), (B, USER)}, NOW)
    book = TraceBook(db.session(A, USER), 8)
    ticket = Ticket(A, ORDER, 1, "waiting")
    db.save(A, "ticket", ORDER, ticket)
    return db, book, ticket


def test_ticket_counts_require_the_saved_revision_and_cannot_be_closing_evidence():
    db, book, ticket = setup_book()
    for wrong in (replace(ticket, store=B), replace(ticket, version=2)):
        assert not book.collect(REF, {"count": 4}, UNTIL, ticket=wrong)
    assert book.collect(REF, {"count": 4}, UNTIL, ticket=ticket)
    assert book.collect(REF, {"count": 4}, UNTIL, ticket=ticket)
    assert not book.collect(NEXT, {"count": 4}, UNTIL, ticket=ticket)
    with pytest.raises(KeyReused):
        book.collect(NEXT, {"count": 5}, UNTIL, ticket=ticket)
    with pytest.raises(KeyReused):
        book.collect(REF, {"count": 4}, UNTIL)
    assert book.replay() == 1
    assert book.results() == {}
    assert db.load(A, "ticket", ORDER) == ticket


def test_reread_never_falls_back_to_an_earlier_revision_or_counts_staff_completion_twice():
    db, book, ticket = setup_book()
    assert book.collect(REF, {"count": 4}, UNTIL, ticket=ticket)
    waiting = {(A, ORDER): NOW - timedelta(minutes=2)}
    assert read_load(book, waiting, confirmed=True) is None
    book.replay()
    load = read_load(book, waiting, confirmed=True)
    assert (load.pies, load.estimated_packing, load.longest_wait) == (4, 0, timedelta(minutes=2))
    notified = replace(ticket, version=4, state="baking", notice="sent")
    db.save(A, "ticket", ORDER, notified)
    assert read_load(book, waiting, confirmed=True) is None
    assert book.collect(NEXT, {"count": 2}, UNTIL, ticket=notified)
    other = Ticket(A, OTHER, 1, "waiting")
    db.save(A, "ticket", OTHER, other)
    assert book.collect(UUID(int=8), {"count": 3}, UNTIL, ticket=other)
    waiting[A, OTHER] = NOW - timedelta(minutes=3)
    book.replay()
    load = read_load(book, waiting, confirmed=True)
    assert (load.pies, load.estimated_packing, load.observed_at) == (3, 2, NOW)
    db.save(A, "ticket", ORDER, replace(notified, version=5, state="done", actual=120))
    for _ in range(2):
        load = read_load(book, waiting, confirmed=True)
        assert (load.pies, load.estimated_packing) == (3, 0)


@pytest.mark.parametrize("removal", ["erase", "expire", "withdraw"])
def test_restoring_ticket_analysis_cannot_restore_removed_counts(removal):
    db, book, ticket = setup_book()
    assert book.collect(REF, {"count": 3}, UNTIL, ticket=ticket)
    book.replay()
    book.backup()
    waiting = {(A, ORDER): NOW}
    assert read_load(book, waiting, confirmed=True).pies == 3
    if removal == "erase":
        book.erase(REF)
    elif removal == "withdraw":
        book.withdraw()
    else:
        db.now = UNTIL
    book.restore()
    assert read_load(book, waiting, confirmed=True) is None
    assert not book.collect(NEXT, {"count": 3}, UNTIL + timedelta(minutes=1), ticket=ticket)
    assert db.load(A, "ticket", ORDER) == ticket


def test_a_rolled_back_ticket_cannot_revive_an_old_count_after_a_newer_revision_is_erased():
    db, book, first = setup_book()
    assert book.collect(REF, {"count": 4}, UNTIL, ticket=first)
    book.replay()
    book.backup()
    newer = replace(first, version=2)
    db.save(A, "ticket", ORDER, newer)
    assert book.collect(NEXT, {"count": 1}, UNTIL, ticket=newer)
    book.replay()
    book.erase(NEXT)
    db.save(A, "ticket", ORDER, first)
    book.restore()
    assert read_load(book, {(A, ORDER): NOW}, confirmed=True) is None


def test_a_conflicting_notice_cannot_move_pies_to_packing_under_the_same_revision():
    db, book, ticket = setup_book()
    baking = replace(ticket, state="baking", version=3)
    db.save(A, "ticket", ORDER, baking)
    assert book.collect(REF, {"count": 4}, UNTIL, ticket=baking)
    book.replay()
    db.save(A, "ticket", ORDER, replace(baking, notice="sent"))
    assert read_load(book, {(A, ORDER): NOW}, confirmed=True) is None


def test_wait_times_must_belong_to_the_authenticated_store_even_when_order_ids_match():
    _, book, ticket = setup_book()
    assert book.collect(REF, {"count": 4}, UNTIL, ticket=ticket)
    book.replay()
    with pytest.raises(PermissionError):
        read_load(book, {(B, ORDER): NOW}, confirmed=True)


def test_current_ticket_identity_and_read_approval_are_rechecked():
    db, book, ticket = setup_book()
    assert book.collect(REF, {"count": 3}, UNTIL, ticket=ticket)
    book.replay()
    with pytest.raises(PermissionError):
        read_load(book, {(A, ORDER): NOW}, confirmed=1)
    for other in (replace(ticket, store=B), replace(ticket, order=OTHER)):
        db.save(A, "ticket", ORDER, other)
        with pytest.raises(PermissionError):
            read_load(book, {(A, ORDER): NOW}, confirmed=True)


def test_pressure_is_continuous_and_includes_unconfirmed_packing():
    from restaurant.operations.kitchen_load import PressureMonitor

    db, book, ticket = setup_book()
    monitor = PressureMonitor(book, max_gap=timedelta(minutes=2))
    waiting = {(A, ORDER): NOW}

    def save(version, count, **kwargs):
        current = replace(ticket, version=version, **kwargs)
        db.save(A, "ticket", ORDER, current)
        assert book.collect(
            UUID(int=version + 100), {"count": count}, NOW + timedelta(hours=2), ticket=current
        )
        book.replay()
        return monitor.observe(waiting, confirmed=True)

    assert save(1, 2).level == "light"
    assert save(2, 3).level == "normal"
    assert save(3, 5).level == "normal"
    first = save(4, 6, state="baking", notice="sent")
    assert (
        first.level,
        first.suggest(at=NOW, enabled=True, rejected=False),
        first.load.estimated_packing,
    ) == ("busy", "extend", 6)
    for i in range(1, 6):
        db.now = NOW + timedelta(minutes=2 * i)
        observed = monitor.observe(waiting, confirmed=True)
        assert observed.suggest(at=db.now, enabled=True, rejected=False) == (
            "extend" if i < 5 else "consider_pause"
        )
    db.now += timedelta(minutes=3)
    assert monitor.observe(waiting, confirmed=True).busy_for == timedelta()
    db.now += timedelta(minutes=1)
    with pytest.raises(PermissionError):
        monitor.observe(waiting, confirmed=False)
    assert monitor.observe(waiting, confirmed=True).busy_for == timedelta()
    db.now = NOW
    assert monitor.observe(waiting, confirmed=True) is None
    assert monitor.observe(waiting, confirmed=True).busy_for == timedelta()
    assert not db.events


def test_stale_disabled_or_refused_pressure_never_suggests_an_action():
    from restaurant.operations.kitchen_load import PressureMonitor

    _, book, ticket = setup_book()
    book.collect(REF, {"count": 6}, UNTIL, ticket=ticket)
    book.replay()
    pressure = PressureMonitor(book, max_gap=timedelta(minutes=1)).observe(
        {(A, ORDER): NOW}, confirmed=True
    )

    def suggest(at=NOW, enabled=True, rejected=False):
        return pressure.suggest(at=at, enabled=enabled, rejected=rejected)

    assert suggest() == "extend"
    assert suggest(enabled=False) is suggest(rejected=True) is None
    assert suggest(at=NOW - timedelta(seconds=1)) is suggest(at=NOW + timedelta(minutes=1)) is None
    assert not book.collect(NEXT, {"count": 2}, NOW + timedelta(days=31))
