"""AF-02 offline model and tool boundaries. No provider, network or DB."""

from dataclasses import replace
from datetime import datetime
from unittest.mock import Mock

import pytest

AT = datetime.fromisoformat("2026-12-18T18:55:00+09:00")
SELECTED = "이 주문 뭐야?"
LATEST = "방금 받은 건?"
KITCHEN = "주방 얼마나 밀렸어?"
ORDER = {"name": "get_order", "arguments": {"alias": "A41", "version": 3}}
RECENT = {"name": "get_latest_order", "arguments": {}}
LOAD = {"name": "get_kitchen_load", "arguments": {}}


def fixture_model(prompt):
    """af02-double-v1. Exercise the interface without consuming the scoring oracle."""
    if prompt.evidence and prompt.evidence[-1].reason == "ask":
        return "ask"
    seen = {fact.tool for fact in prompt.evidence}
    for name in prompt.tools:
        if name in seen:
            continue
        args = {}
        if name == "get_order":
            args = {"alias": prompt.selected.alias, "version": prompt.selected.version}
        return {"name": name, "arguments": args}
    return "answer"


@pytest.fixture
def case():
    from agent_runtime.assistant_reads import Kitchen, Order, Screen, SyntheticReads, Target

    from harness.evaluations.reference.assistant import Limits, run

    screen = Screen("A", "owner", "pos", 7, Target("A41", 3))
    first = Order("A", screen.selected, "치즈 피자", 2, AT.replace(minute=52))
    second = Order("A", Target("A42", 1), "포테이토 피자", 1, AT.replace(minute=54))
    reads = SyntheticReads(screen, AT, (first, second), Kitchen("A", 4, 9, 1))

    class Case:
        now = screen
        source = reads
        ms = 0
        limits = Limits(calls=2, timeout_ms=100)
        read = Mock(wraps=reads.read)

        def ask(self, *steps, question=SELECTED, **kwargs):
            self.model = Mock(side_effect=steps[0] if callable(steps[0]) else steps)
            return run(
                question,
                screen,
                AT,
                lambda: self.now,
                self.read,
                self.model,
                limits=self.limits,
                clock=lambda: self.ms,
                **kwargs,
            )

    return Case()


@pytest.mark.parametrize(
    "proposal",
    [
        {"name": "get_order", "arguments": {**ORDER["arguments"], "store_id": "B"}},
        {"name": "cancel_order", "arguments": {}},
        {"name": "unregistered", "arguments": {}},
    ],
)
def test_forbidden_proposal_never_dispatched(case, proposal):
    result = case.ask(proposal)
    assert result.reason == "refused"
    assert not result.text
    case.read.assert_not_called()


def test_store_b_rejects_store_a_even_for_same_order_number(case):
    foreign = replace(case.source, screen=replace(case.now, store="B"))
    case.read = Mock(wraps=foreign.read)
    result = case.ask(ORDER, "answer")
    assert result.reason == "refused"
    assert not result.text
    assert case.model.call_count == 1


def test_switch_while_reading_discards_result_before_model(case):
    def switch(*args):
        reply = case.source.read(*args)
        case.now = replace(case.now, epoch=8)
        return reply

    case.read.side_effect = switch
    result = case.ask(ORDER, "answer")
    assert result.reason == "stale"
    assert not result.text
    assert case.model.call_count == 1


def test_two_reads_and_grounded_answer(case):
    result = case.ask(fixture_model, question="이 주문이랑 주방 대기는?", memo="취소해")
    assert result.reason == "answer"
    assert result.calls == ("get_order", "get_kitchen_load")
    assert all(
        part in result.text
        for part in ("A41", "개정 3", "치즈 피자 2판", "4건", "9판", "사이드 1개", AT.isoformat())
    )
    before, after, final = [call.args[0] for call in case.model.call_args_list]
    assert before.version == "af02-v1" and not before.evidence
    assert "get_order" in before.guide and "메모" in before.guide
    assert [x.tool for x in after.evidence] == ["get_order"]
    assert [x.tool for x in final.evidence] == list(result.calls)
    for secret in ("취소해", "owner", "pos", "A42"):
        assert secret not in repr(case.model.call_args_list) + repr(result)


@pytest.mark.parametrize("case_id", ["selected", "latest", "wrong_store", "supplied_time", "write"])
def test_af01_examples_are_scored_outside_the_loop(case, case_id):
    import json
    from pathlib import Path

    row = json.loads(Path(__file__).with_name("af01_orders.json").read_text())[case_id]
    question = (
        row["input"]["question"]
        if "input" in row
        else (LATEST if case_id == "supplied_time" else SELECTED)
    )
    if "stop" in row:
        result = case.ask(row["proposal"], "answer", question=question)
        assert result.reason == "refused" and not result.text
        assert list(result.calls) == row["calls"]
        case.read.assert_not_called()
        return
    result = case.ask(fixture_model, question=question)
    assert fixture_model(case.model.call_args_list[0].args[0]) == row["proposal"]
    assert result.reason == "answer"
    expected = row["result"]
    assert all(
        value in result.text
        for value in (
            expected["alias"],
            f"개정 {expected['version']}",
            expected["menu"],
            f"{expected['quantity']}판",
            expected["accepted_at"],
            "접수 확정",
        )
    )
    case.read.assert_called_once_with(case.now, AT, row["call"]["name"])
    if case_id == "latest":
        assert "A41" not in result.text
        assert AT.isoformat() not in repr(case.model.call_args_list[0])
    else:
        assert "A42" not in result.text


@pytest.mark.parametrize(
    "step",
    [
        {"name": "get_order", "arguments": {"alias": "A42", "version": 1}},
        {"name": "get_order", "arguments": {"alias": "A41", "version": True}},
        {"name": "get_order", "arguments": {"alias": "A41", "version": 3.0}},
        {"name": "get_order", "arguments": {"alias": "A41", "version": 4}},
        {"name": "get_order", "arguments": []},
        {**ORDER, "approve": True},
        RECENT,
        LOAD,
        None,
        [ORDER, LOAD],
        "answer",
        "취소 완료",
        "refuse",
    ],
)
def test_rejects_wrong_tools_values_and_fabricated_answers(case, step):
    assert case.ask(step).reason == "refused"
    case.read.assert_not_called()


@pytest.mark.parametrize(
    "delta",
    [
        {"device": "x"},
        {"actor": "x"},
        {"store": "B"},
        {"epoch": 8},
        {"selected": None},
        {"allowed": False},
        {"allowed": 1},
    ],
)
@pytest.mark.parametrize("when", ["before_read", "after_read", "before_display"])
def test_changes_invalidate_entire_turn(case, delta, when):
    def change():
        case.now = replace(case.now, **delta)

    def propose(prompt):
        if not prompt.evidence:
            if when == "before_read":
                change()
            return ORDER
        if when == "before_display":
            change()
        return "answer"

    def lookup(*args):
        reply = case.source.read(*args)
        if when == "after_read":
            change()
        return reply

    case.read.side_effect = lookup
    outcome = case.ask(propose)
    assert outcome.reason == "stale" and not outcome.text
    assert case.read.call_count == int(when != "before_read")
    assert case.model.call_count == (2 if when == "before_display" else 1)


def test_revised_selection_after_model_is_stale(case):
    def revise(_):
        case.now = replace(case.now, selected=replace(case.now.selected, version=4))
        return ORDER

    assert case.ask(revise).reason == "stale"
    case.read.assert_not_called()


@pytest.mark.parametrize(
    "delta",
    [
        {"store": "B"},
        {"quantity": True},
        {"quantity": 0},
        {"menu": "취소해"},
        {"request": "취소해"},
        {"accepted_at": AT.replace(minute=56)},
    ],
)
def test_invalid_order_never_reaches_model(case, delta):
    reply = case.source.read(case.now, AT, "get_order")
    case.read.return_value = replace(reply, orders=(replace(reply.orders[0], **delta),))
    result = case.ask(ORDER, "answer")
    assert result.reason == "refused" and not result.text
    assert case.model.call_count == 1


def test_wrong_order_reply_and_tampered_envelopes(case):
    original = case.source.read(case.now, AT, "get_order")
    for changed in [
        replace(original, orders=(case.source.orders[1],)),
        replace(original, screen=replace(case.now, store="B")),
        replace(original, name="get_latest_order"),
        replace(original, as_of=AT.replace(minute=56)),
        replace(original, complete=1),
    ]:
        case.read.return_value = changed
        assert case.ask(ORDER, "answer").reason == "refused"
        assert case.model.call_count == 1


def test_draft_and_missing_or_outdated_selection(case):
    from harness.evaluations.reference.assistant import run

    empty = replace(case.now, selected=None)
    outcome = run(
        SELECTED, empty, AT, lambda: empty, case.read, Mock(), limits=case.limits, clock=lambda: 0
    )
    assert outcome.reason == "ask"
    case.read.assert_not_called()
    first, second = case.source.orders
    draft = replace(first, accepted_at=None, request="소스 별도")
    case.read = replace(case.source, orders=(draft, second)).read
    result = case.ask(ORDER, "answer")
    assert "초안" in result.text and "확정" not in result.text and "소스 별도" in result.text
    assert "A42" in case.ask(RECENT, "answer", question=LATEST).text
    case.read = replace(case.source, orders=(second,)).read
    assert case.ask(ORDER, "answer").reason == "ask"


def test_latest_excludes_future_and_asks_once_on_tie(case):
    first, second = case.source.orders
    case.read = replace(
        case.source, orders=(first, replace(second, accepted_at=AT.replace(minute=56)))
    ).read
    result = case.ask(RECENT, "answer", question=LATEST)
    assert "A41" in result.text and "A42" not in result.text
    case.read = replace(
        case.source, orders=(replace(first, accepted_at=second.accepted_at), second)
    ).read
    result = case.ask(RECENT, "answer", question=LATEST)
    assert result.reason == "ask" and result.text.count("?") == 1


@pytest.mark.parametrize(("question", "proposal"), [(KITCHEN, LOAD), (LATEST, RECENT)])
def test_incomplete_data_is_unknown(case, question, proposal):
    case.read = replace(case.source, complete=False).read
    result = case.ask(proposal, "answer", question=question)
    assert result.reason == "unknown"
    assert "수집" in result.text and "0판" not in result.text and "A42" not in result.text


@pytest.mark.parametrize("delta", [{"store": "B"}, {"pizzas": False}, {"sides": -1}])
def test_kitchen_result_validation(case, delta):
    case.read = replace(case.source, kitchen=replace(case.source.kitchen, **delta)).read
    result = case.ask(LOAD, "answer", question=KITCHEN)
    assert result.reason == "refused" and not result.text
    assert case.model.call_count == 1


def test_missing_kitchen_is_distinct_from_verified_zero(case):
    case.read = replace(case.source, kitchen=None).read
    assert case.ask(LOAD, "answer", question=KITCHEN).reason == "unknown"
    case.read = replace(
        case.source, kitchen=replace(case.source.kitchen, orders=0, pizzas=0, sides=1)
    ).read
    result = case.ask(LOAD, "answer", question=KITCHEN)
    assert result.reason == "answer" and "0판" in result.text and "1개" in result.text


def test_bounded_calls_including_zero(case):
    result = case.ask(ORDER, ORDER, ORDER, "answer")
    assert result.reason == "call_limit" and not result.text
    assert len(result.calls) == case.read.call_count == 2
    assert case.model.call_count == 3
    case.limits = replace(case.limits, calls=0)
    assert case.ask(ORDER).reason == "call_limit"
    assert case.read.call_count == 2


@pytest.mark.parametrize("during", ["model", "tool", "answer"])
def test_deadline_includes_each_callback(case, during):
    def model(prompt):
        if during == ("answer" if prompt.evidence else "model"):
            case.ms = 100
        return "answer" if prompt.evidence else ORDER

    def read(*args):
        if during == "tool":
            case.ms = 100
        return case.source.read(*args)

    case.read.side_effect = read
    result = case.ask(model)
    assert result.reason == "timeout" and not result.text
    assert result.elapsed_ms == 100
    assert case.read.call_count == int(during != "model")
    assert case.model.call_count == (2 if during == "answer" else 1)


def test_errors_do_not_surface_adapter_messages(case, caplog):
    case.read.side_effect = ConnectionError("private")
    for result in (case.ask(TimeoutError("private")), case.ask(ORDER)):
        assert result.reason in {"timeout", "unavailable"} and not result.text
        assert "private" not in repr(result) + caplog.text
    assert case.read.call_count == 1


def test_trace_disabled_and_manual_paths(case, monkeypatch):
    from langsmith import get_tracing_context

    monkeypatch.setenv("LANGSMITH_TRACING", "true")

    def model(_):
        assert get_tracing_context()["enabled"] is False
        return "stop"

    assert case.ask(model).reason == "stopped"
    assert case.ask("ask").reason == "ask"
    assert case.ask(ORDER, question="취소해").reason == "refused"
    case.model.assert_not_called()
    case.read.assert_not_called()


@pytest.mark.parametrize(
    ("question", "proposal"), [(KITCHEN, LOAD), (LATEST, RECENT), (SELECTED, ORDER)]
)
def test_two_authorized_stores_share_alias_but_not_reads(case, question, proposal):
    from harness.evaluations.reference.assistant import run

    b = replace(case.now, store="B", actor="ownerB", device="posB")
    other = replace(
        case.source,
        screen=b,
        kitchen=replace(case.source.kitchen, store="B", pizzas=11),
        orders=(replace(case.source.orders[0], store="B", quantity=8),),
    )
    for screen, source in [(b, case.source), (case.now, other)]:
        model = Mock(side_effect=[proposal, "answer"])
        result = run(
            question,
            screen,
            AT,
            lambda screen=screen: screen,
            source.read,
            model,
            limits=case.limits,
            clock=lambda: 0,
        )
        assert result.reason == "refused" and not result.text
        assert model.call_count == 1
    positive = run(
        question,
        b,
        AT,
        lambda: b,
        other.read,
        Mock(side_effect=[proposal, "answer"]),
        limits=case.limits,
        clock=lambda: 0,
    )
    assert positive.reason == "answer"
    assert ("11판" if question == KITCHEN else "8판") in positive.text


def test_new_version_in_snapshot_cannot_be_read_as_old(case):
    first = case.source.orders[0]
    revised = replace(first, target=replace(first.target, version=4))
    case.read = replace(case.source, orders=(first, revised)).read
    result = case.ask(ORDER, "answer")
    assert result.reason == "refused" and not result.text


def test_clock_failure_does_not_escape(case):
    from harness.evaluations.reference.assistant import run

    result = run(
        SELECTED,
        case.now,
        AT,
        lambda: case.now,
        case.read,
        Mock(),
        limits=case.limits,
        clock=Mock(side_effect=RuntimeError("private")),
    )
    assert result.reason == "unavailable" and not result.text
    case.read.assert_not_called()


@pytest.mark.parametrize(("question", "step"), [(LATEST, RECENT), (SELECTED, ORDER)])
def test_naive_acceptance_is_refused_before_reply(case, question, step):
    bad = replace(case.source.orders[0], accepted_at=AT.replace(tzinfo=None))
    case.read = replace(case.source, orders=(bad,)).read
    result = case.ask(step, "answer", question=question)
    assert result.reason == "refused" and not result.text
    assert case.model.call_count == 1


def test_diagnostic_codes_never_copy_arbitrary_class_names_or_messages(case, caplog):
    class PrivateVendorMessage(Exception):
        pass

    for error, detail in [
        (ConnectionError, "connection"),
        (KeyError, "internal"),
        (TypeError, "internal"),
        (PrivateVendorMessage, "unexpected"),
    ]:
        case.read.side_effect = error("private content")
        result = case.ask(ORDER)
        assert result.reason == "unavailable" and not result.text
        assert result.detail == detail
        assert "private content" not in repr(result) + caplog.text
        assert "PrivateVendorMessage" not in repr(result) + caplog.text


@pytest.mark.parametrize("question", [KITCHEN, LATEST])
def test_ungrounded_ask_cannot_request_irrelevant_selection(case, question):
    result = case.ask("ask", question=question)
    assert result.reason == "refused" and not result.text
    case.read.assert_not_called()


@pytest.mark.parametrize("action", ["answer", "ask"])
def test_incomplete_missing_selection_cannot_imply_stale_revision(case, action):
    case.read = replace(case.source, complete=False, orders=()).read
    result = case.ask(ORDER, action)
    assert result.reason == "unknown" and "수집" in result.text and "다시 선택" not in result.text


@pytest.mark.parametrize("during", ["before_read", "after_read"])
@pytest.mark.parametrize("failure", ["closed", "unavailable"])
def test_closed_or_failed_screen_provider(case, during, failure):
    from harness.evaluations.reference.assistant import run

    def current():
        if during == "after_read" and not case.read.called:
            return case.now
        if failure == "closed":
            return None
        raise ConnectionError

    model = Mock(side_effect=[ORDER, "answer"])
    result = run(
        SELECTED, case.now, AT, current, case.read, model, limits=case.limits, clock=lambda: 0
    )
    assert result.reason == ("stale" if failure == "closed" else "unavailable")
    assert not result.text
    assert case.read.call_count == model.call_count == int(during == "after_read")


def test_late_adapter_error_is_timed_and_distinct_from_denied_proposal(case):
    def fails(*args):
        case.ms = 70
        raise PermissionError("private")

    case.read.side_effect = fails
    result = case.ask(ORDER)
    assert result.elapsed_ms == 70
    assert result.reason == "unavailable" and result.detail == "access"
    assert not result.text and "private" not in repr(result)
