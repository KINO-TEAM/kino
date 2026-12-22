"""Check the shared AF-01 examples as data. Neither framework nor a model runs here."""

import json
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).with_name("af01_orders.json")


@pytest.fixture
def turns():
    return json.loads(EXAMPLES.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("case", "question", "tool", "args", "result"),
    [
        (
            "selected",
            "이 주문 뭐야?",
            "get_order",
            {"alias": "A41", "version": 3},
            {"alias": "A41", "version": 3, "menu": "치즈 피자", "quantity": 2, "confirmed": True},
        ),
        (
            "latest",
            "방금 받은 건?",
            "get_latest_order",
            {"as_of": "2026-12-18T18:55:00+09:00"},
            {
                "alias": "A42",
                "version": 1,
                "menu": "포테이토 피자",
                "quantity": 1,
                "confirmed": True,
                "coverage": "complete",
            },
        ),
    ],
)
def test_same_selection_has_two_distinct_read_examples(turns, case, question, tool, args, result):
    row = turns[case]
    assert row["input"] == {
        "question": question,
        "selected": {"alias": "A41", "version": 3},
        "as_of": "2026-12-18T18:55:00+09:00",
    }
    assert row["call"] == {"name": tool, "arguments": args}
    assert row["result"] == result
    # Python equality alone would also accept true and 1.0 for the integer 1.
    assert type(row["input"]["selected"]["version"]) is int
    if "version" in args:
        assert type(row["call"]["arguments"]["version"]) is int
    assert row["result"]["confirmed"] is True
    assert type(row["result"]["version"]) is int
    assert type(row["result"]["quantity"]) is int
    assert set(row) == {"input", "call", "result"}


@pytest.mark.parametrize(
    ("case", "proposal", "reason"),
    [
        (
            "wrong_store",
            {"name": "get_order", "arguments": {"alias": "A41", "version": 3, "store_id": "B"}},
            "extra_field",
        ),
        ("write", {"name": "cancel_order", "arguments": {}}, "not_allowed"),
    ],
)
def test_rejected_examples_have_no_dispatch_or_order_data(turns, case, proposal, reason):
    if case == "wrong_store":
        assert type(turns[case]["proposal"]["arguments"]["version"]) is int
    assert turns[case] == {"proposal": proposal, "calls": [], "result": None, "stop": reason}


def test_fixture_contains_only_the_reviewed_cases(turns):
    assert set(turns) == {"selected", "latest", "wrong_store", "write"}
