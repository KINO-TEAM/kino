"""OPS-02 rehearsal. A confirmed preference can only reorder existing candidates."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest

from fixtures.memory_rehearsal import CandidateSet, Evidence, Memory, Scope, suggest

A, B, STAFF, OTHER, ITEM, ALT, BASE, EXTRA, SOURCE, REVIEWER = (UUID(int=i) for i in range(1, 11))
NOW = datetime(2026, 1, 2, tzinfo=UTC)
HOUR = timedelta(hours=1)
SCOPE = Scope(A, STAFF, ITEM)
OPTIONS = CandidateSet((BASE, ALT), required=("size", "dough"), can_write=False, approved=False)
RULE = Evidence(SCOPE, ALT, SOURCE, REVIEWER, NOW - HOUR, NOW + HOUR)


def repository(rows):
    return Memory(
        rows, sources={SOURCE: RULE, UUID(int=99): replace(RULE, source=UUID(int=99), choice=BASE)}
    )


def test_no_repository_or_stopped_memory_preserves_questions_and_evidence(monkeypatch):
    memory = repository([RULE])
    assert suggest(SCOPE, OPTIONS, NOW, memory).choices == (ALT, BASE)
    memory.stop()

    def unexpected(*args, **kwargs):
        pytest.fail("unexpected read")

    with monkeypatch.context() as patch:
        patch.setattr(Memory, "_read", unexpected)
        assert suggest(SCOPE, OPTIONS, NOW) == OPTIONS
        assert suggest(SCOPE, OPTIONS, NOW, memory) == OPTIONS
    assert memory.audit(SCOPE) == (RULE,)
    assert memory.audit(replace(SCOPE, store=B)) == ()


def test_confirmation_changes_only_ranking_never_grants_permission_approval_or_options():
    memory = repository([RULE])
    result = suggest(SCOPE, OPTIONS, NOW, memory)
    assert result == replace(OPTIONS, choices=(ALT, BASE))
    assert OPTIONS.choices == (BASE, ALT)
    assert result.required == ("size", "dough") and not result.approved and not result.can_write
    assert memory.audit(SCOPE)[0].source == SOURCE
    assert memory.audit(SCOPE)[0].confirmed_by == REVIEWER


@pytest.mark.parametrize(
    "change",
    [
        {"scope": replace(SCOPE, store=B)},
        {"scope": replace(SCOPE, reader=OTHER)},
        {"scope": replace(SCOPE, item=EXTRA)},
        {"source": None},
        {"source": UUID(int=333)},
        pytest.param({"confirmed_by": OTHER}, id="source-reviewer-mismatch-only"),
        {"confirmed_by": None},
        {"confirmed_at": None},
        {"confirmed_at": NOW + HOUR},
        {"expires": NOW},
        {"expires": NOW - HOUR},
        {"expires": None},
        {"expires": NOW.replace(tzinfo=None)},
        {"choice": EXTRA},
    ],
)
def test_foreign_unconfirmed_expired_or_unavailable_never_change_ranking(change):
    memory = repository([replace(RULE, **change)])
    assert suggest(SCOPE, OPTIONS, NOW, memory) == OPTIONS


def test_conflicting_rules_and_time_boundaries_fail_closed():
    memory = repository([RULE, replace(RULE, source=UUID(int=99), choice=BASE)])
    assert suggest(SCOPE, OPTIONS, NOW, memory) == OPTIONS
    one = repository([RULE])
    assert suggest(SCOPE, OPTIONS, NOW - HOUR, one).choices == (ALT, BASE)
    assert suggest(SCOPE, OPTIONS, NOW + HOUR, one) == OPTIONS
    assert suggest(SCOPE, OPTIONS, NOW.replace(tzinfo=None), one) == OPTIONS


def test_mixed_stores_and_readers_are_filtered_before_ranking():
    other = replace(SCOPE, store=B)
    foreign = replace(RULE, scope=other, source=UUID(int=99), choice=BASE)
    memory = Memory([foreign, RULE], sources={SOURCE: RULE, foreign.source: foreign})
    assert suggest(SCOPE, OPTIONS, NOW, memory).choices == (ALT, BASE)
    assert suggest(other, OPTIONS, NOW, memory) == OPTIONS
    assert memory.audit(SCOPE) == (RULE,)
    assert memory.audit(other) == (foreign,)
    assert memory.audit(replace(SCOPE, reader=OTHER)) == ()


def test_misrouted_evidence_never_promotes_candidates(monkeypatch):
    memory = repository([RULE])
    foreign = replace(RULE, scope=replace(SCOPE, store=B))
    monkeypatch.setattr(memory, "_read", lambda scope: (foreign,))
    assert suggest(SCOPE, OPTIONS, NOW, memory) == OPTIONS


def test_ai01_asks_for_missing_selection_without_calling_tools():
    from unittest.mock import Mock

    from harness.evaluations.reference.intent import Focus, Line, Plan, Session, evaluate

    focus = Focus("draft", 1, "sheet", (Line("x", 1), Line("y", 2)), None)
    session = Session("A", "operator", focus)
    tools = Mock()
    assert evaluate("이거 한 판 더", session, lambda: session, tools) == Plan("ask_line")
    assert not tools.mock_calls


def test_reusing_a_known_source_cannot_substitute_different_content_or_extend_expiry():
    third = UUID(int=27)
    menu = replace(OPTIONS, choices=(BASE, ALT, third))
    assert suggest(SCOPE, menu, NOW, repository([replace(RULE, choice=third)])) == menu
    extended = replace(RULE, expires=NOW + 2 * HOUR)
    assert suggest(SCOPE, menu, NOW + HOUR, repository([extended])) == menu


@pytest.mark.parametrize(
    "change",
    [
        {"expires": None},
        {"expires": NOW.replace(tzinfo=None)},
        {"confirmed_at": NOW + HOUR},
        {"confirmed_at": None},
        {"confirmed_by": None},
        {"choice": EXTRA},
    ],
)
def test_source_match_alone_is_insufficient(change):
    row = replace(RULE, **change)
    assert suggest(SCOPE, OPTIONS, NOW, Memory([row], sources={SOURCE: row})) == OPTIONS


def test_ranking_is_a_stable_permutation_that_cannot_change_requirements_or_authority():
    from collections import Counter
    from itertools import product

    memory = repository([RULE])
    for size in range(6):
        for choices in product((ALT, BASE, EXTRA), repeat=size):
            for write, approved in product((False, True), repeat=2):
                before = CandidateSet(choices, ("size", "dough"), write, approved)
                after = suggest(SCOPE, before, NOW, memory)
                assert Counter(after.choices) == Counter(choices)
                assert replace(after, choices=choices) == before
                assert [c for c in choices if c != ALT] == [c for c in after.choices if c != ALT]
                assert suggest(SCOPE, after, NOW, memory) == after


def test_without_injection_no_store_is_constructed_or_queried(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("unexpected implicit store")

    monkeypatch.setattr(Memory, "__init__", unexpected)
    monkeypatch.setattr(Memory, "preference", unexpected)
    assert suggest(SCOPE, OPTIONS, NOW) == OPTIONS
