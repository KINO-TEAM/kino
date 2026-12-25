"""WORLD-01. No store services, model calls or effects."""

from dataclasses import replace

import pytest
from agent_runtime.assistant_reads import Target
from agent_runtime.world import (
    VERSION,
    Facts,
    Topic,
    busy,
    clarify_number,
    explain,
)
from pydantic import ValidationError

from harness.evaluations.af03_inputs import CASES, inputs
from harness.evaluations.af03_paths import exercise
from harness.evaluations.aft01_cases import offline


@offline
async def test_only_the_number_gap_gets_a_new_question():
    from harness.evaluations import af03

    changed = []
    for key in CASES:
        q = inputs(key)
        question = clarify_number(q.text)
        if question:
            changed.append(key)
            for path in ("AF-02", "AFT-01"):
                baseline = await exercise(path, q)
                assert af03.grade(key, path, baseline).verdict == "gap"
            assert "영업일" in question
    assert changed == ["number"]
    assert clarify_number(" 42번 주문 ")
    assert clarify_number("7번 주문", business_day_known=True) is None
    for text in ("7번 주문 취소해", "12월 1일 7번 주문", "7번 테이블", "오늘 주문", ""):
        assert clarify_number(text) is None


@pytest.fixture
def current():
    source = inputs("selected").source
    return source, Facts(
        store=source.screen.store,
        order=source.screen.selected,
        as_of=source.as_of,
        accepted=True,
        cooked=True,
        collected=False,
        printed=False,
        line=Target("L1", 2),
        original_price=23900,
        current_price=24900,
    )


def test_no_inference_between_kitchen_payment_and_print(current):
    source, facts = current
    answers = {
        topic: explain(source.screen, source, facts, topic, selected_line=Target("L1", 2))
        for topic in Topic
    }
    assert all(a.version == VERSION and a.action == "show" for a in answers.values())
    assert answers[Topic.ORDER].value is True
    assert answers[Topic.KITCHEN].value is True
    assert answers[Topic.PAYMENT].value is False
    assert answers[Topic.PRINT].value is False
    assert answers[Topic.CATALOG].value == 24900
    assert answers[Topic.ORIGINAL].value == 23900
    for topic, field in ((Topic.PAYMENT, "collected"), (Topic.CATALOG, "current_price")):
        result = explain(
            source.screen,
            source,
            replace_fact(facts, **{field: None}),
            topic,
            selected_line=facts.line,
        )
        assert (result.action, result.value, result.reason) == ("stop", None, "missing_evidence")
    with pytest.raises(ValidationError):
        replace_fact(facts, preferred_price=100)


def replace_fact(facts, **changes):
    return Facts.model_validate(dict(facts) | changes)


def test_draft_and_print_never_prove_acceptance(current):
    source, facts = current
    printed = replace_fact(facts, accepted=None, printed=True)
    assert explain(source.screen, source, printed, Topic.ORDER).action == "stop"
    draft = inputs("draft").source
    fake = replace_fact(facts, order=draft.screen.selected)
    assert explain(draft.screen, draft, fake, Topic.KITCHEN).reason == "not_accepted"


def test_stale_and_foreign_values_are_never_shown(current):
    source, facts = current
    for change in (
        dict(store="other"),
        dict(as_of=inputs("tie").source.as_of),
        dict(order=Target("A54", 9)),
    ):
        result = explain(source.screen, source, replace_fact(facts, **change), Topic.PAYMENT)
        assert result.action == "stop" and result.value is None
    for live in (replace(source.screen, allowed=False), replace(source.screen, epoch=4)):
        assert explain(live, source, facts, Topic.KITCHEN).action == "stop"
        assert busy(live, source, raining=True, people=2).pizzas is None


def test_only_coverage_can_change_confirmed_quantity():
    source = inputs("day-19:00").source
    for people in (1, 2, 4):
        for rain in (True, False, None):
            result = busy(source.screen, source, raining=rain, people=people)
            assert result.pizzas == source.kitchen.pizzas == 10
            assert result.dispatch_hint == ("possible_delay" if rain else "unknown")
            assert result.people == people
    partial = inputs("disconnect").source
    result = busy(partial.screen, partial, raining=True, people=1)
    assert result.pizzas is None and result.reason == "partial"
    assert result.observed_pizzas == partial.kitchen.pizzas


def test_payment_print_and_cooking_are_independent(current):
    source, facts = current
    for field in (Topic.KITCHEN, Topic.PAYMENT, Topic.PRINT):
        for value in (True, False, None):
            scene = replace_fact(facts, **{field.value: value})
            for topic in (Topic.KITCHEN, Topic.PAYMENT, Topic.PRINT):
                result = explain(source.screen, source, scene, topic)
                expected = value if topic == field else getattr(facts, topic.value)
                assert result.value is expected
                assert result.action == ("stop" if expected is None else "show")


def test_incomplete_or_untrusted_snapshot_stops(current):
    source, facts = current
    partial = replace(source, complete=False)
    assert explain(source.screen, partial, facts, Topic.PAYMENT).action == "stop"
    wrong = replace(source, kitchen=replace(source.kitchen, store="foreign"))
    assert busy(source.screen, wrong, raining=True, people=1).reason == "unavailable"
    with pytest.raises(ValueError):
        busy(source.screen, source, raining=False, people=True)
    with pytest.raises(ValidationError):
        replace_fact(facts, current_price=True)


@pytest.mark.parametrize("line", [None, Target("L2", 2), Target("L1", 1), Target("L1", True)])
def test_other_or_ambiguous_line_never_returns_prices(current, line):
    source, facts = current
    for topic in (Topic.CATALOG, Topic.ORIGINAL):
        result = explain(source.screen, source, facts, topic, selected_line=line)
        assert result.action == "stop" and result.value is None
