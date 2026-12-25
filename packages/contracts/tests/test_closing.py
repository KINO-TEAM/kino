"""CLOSE-01 synthetic wire contract. No external records or settlement calls."""

from copy import deepcopy
from uuid import UUID

import pytest
from kino_contracts.closing import ClosingRequest, ClosingResult
from kino_contracts.schema import openapi_document
from pydantic import ValidationError

STORE = UUID(int=1)
FIRST, SECOND = "synthetic-S01", "synthetic-S02"


def sheet():
    return dict(
        source="synthetic-pos",
        store_id=str(STORE),
        business_date="2026-12-21",
        cutoff="03:00",
        channel="baemin",
        currency="KRW",
        basis="order_total",
        discounts="after_store_discount",
        cancellations="partial_on_order_day",
        row_unit="order",
        rows=[
            dict(local_id=1, common_key=FIRST, total=24900),
            dict(local_id=2, common_key=SECOND, total=25300),
        ],
    )


def request(**changes):
    return ClosingRequest.model_validate(
        {
            "base": sheet(),
            "other": sheet() | {"source": "synthetic-channel"} | changes,
        }
    )


def result():
    return dict(
        scope="orders",
        base_total=50200,
        other_total=50200,
        delta=0,
        differences=[
            dict(common_key=FIRST, base=24900, other=25300, delta=400),
            dict(common_key=SECOND, base=25300, other=24900, delta=-400),
        ],
    )


@pytest.mark.parametrize(
    "change",
    [
        {"business_date": "2026-02-30"},
        {"business_date": 0},
        {"currency": "USD"},
        {"cutoff": "24:00"},
        {"cancellations": "?"},
        {"memo": "test"},
        {"customer_id": 1},
        {"rows": []},
        {"rows": [sheet()["rows"][0] | {"address": "test"}]},
        {"rows": [sheet()["rows"][0] | {"common_key": "free text"}]},
    ],
)
def test_invalid_metadata_and_extra_columns(change):
    with pytest.raises(ValidationError):
        request(**change)


@pytest.mark.parametrize("value", [True, "25000", 2.1, -1, 2**53])
def test_only_exact_won(value):
    with pytest.raises(ValidationError):
        request(rows=[dict(local_id=1, common_key=FIRST, total=value)])


@pytest.mark.parametrize(
    "change",
    [
        {"store_id": str(UUID(int=2))},
        {"business_date": "2026-12-22"},
        {"cutoff": "04:00"},
        {"channel": "yogiyo"},
        {"basis": "settlement"},
        {"discounts": "no_discount"},
        {"cancellations": "partial_on_cancel_day"},
        {"source": "synthetic-pos"},
    ],
)
def test_unavailable_never_exposes_amounts(change):
    req = request(**change)
    assert req.limit(STORE) == "unavailable"
    with pytest.raises(ValueError):
        req.check_result(STORE, result())
    with pytest.raises(ValidationError):
        ClosingResult.model_validate(dict(scope="unavailable", reason="basis", base_total=0))


def test_authenticated_store_must_match_both_sources():
    assert request().limit(UUID(int=3)) == "unavailable"


def test_missing_common_key_caps_scope_even_for_one_row():
    rows = sheet()["rows"]
    rows[1]["common_key"] = None
    rows[1]["total"] += 400
    req = request(rows=rows)
    assert req.limit(STORE) == "totals"
    req.check_result(STORE, dict(scope="totals", base_total=50200, other_total=50600, delta=400))
    with pytest.raises(ValueError):
        req.check_result(STORE, result())
    with pytest.raises(ValidationError):
        ClosingResult.model_validate(result() | {"scope": "totals"})


def test_offsetting_differences_remain_visible_and_signed():
    rows = sheet()["rows"]
    rows[0]["total"], rows[1]["total"] = 25300, 24900
    req = request(rows=rows)
    assert req.limit(STORE) == "orders"
    actual = req.check_result(STORE, result())
    assert [d.delta for d in actual.root.differences] == [400, -400]
    assert ClosingResult.model_validate_json(actual.model_dump_json()) == actual
    for change in (
        {"delta": -400},
        {"other_total": 0},
        {"differences": [result()["differences"][0]]},
    ):
        with pytest.raises(ValidationError):
            ClosingResult.model_validate(result() | change)
    wrong = result()
    wrong["differences"][0]["delta"] = -400
    with pytest.raises(ValidationError):
        ClosingResult.model_validate(wrong)


def test_duplicate_or_inconsistent_groups_are_not_comparable():
    rows = [deepcopy(sheet()["rows"][0]) for _ in range(3)]
    assert request(rows=rows).limit(STORE) == "unavailable"
    assert request(rows=rows, row_unit="item").limit(STORE) == "orders"
    rows[0]["total"] += 1
    assert request(rows=rows, row_unit="item").limit(STORE) == "unavailable"
    rows[0]["local_id"] = 2
    assert request(rows=rows, row_unit="item").limit(STORE) == "unavailable"


def test_proposal_is_registered_without_route():
    doc = openapi_document()
    assert not doc["paths"]
    for name in ("ClosingRequest", "ClosingResult"):
        assert doc["components"]["schemas"][name]["x-kino-proposal"]


def test_consistent_looking_result_cannot_hide_an_offsetting_pair_or_pad_totals():
    rows = sheet()["rows"]
    rows[0]["total"], rows[1]["total"] = 25300, 24900
    req = request(rows=rows)
    for change in ({"differences": []}, {"other_total": 50300, "base_total": 50300}):
        with pytest.raises(ValueError):
            req.check_result(STORE, result() | change)


def test_item_repetition_and_unknown_key_still_require_the_actual_totals():
    rows = [dict(local_id=1, total=24900)] * 3
    req = request(row_unit="item", rows=rows)
    req.check_result(STORE, dict(scope="totals", base_total=50200, other_total=24900, delta=-25300))
    with pytest.raises(ValueError):
        req.check_result(
            STORE, dict(scope="totals", base_total=50200, other_total=74700, delta=24500)
        )


def test_missing_order_is_not_a_zero_won_sale():
    req = request(rows=[sheet()["rows"][0], dict(local_id=3, common_key="synthetic-S03", total=0)])
    payload = dict(
        scope="orders",
        base_total=50200,
        other_total=24900,
        delta=-25300,
        differences=[
            dict(common_key=SECOND, base=25300, other=None, delta=-25300),
            dict(common_key="synthetic-S03", base=None, other=0, delta=0),
        ],
    )
    req.check_result(STORE, payload)
    payload["differences"].pop()
    with pytest.raises(ValueError):
        req.check_result(STORE, payload)


def test_synthetic_input_error_does_not_echo_raw_value():
    private_value = "PRIVATE-SAMPLE-DO-NOT-LOG"
    with pytest.raises(ValidationError) as err:
        request(rows=[sheet()["rows"][0] | {"address": private_value}])
    assert private_value not in str(err.value)
    assert private_value not in str(err.value.errors(include_input=False, include_context=False))


def test_no_unverified_key_or_undecided_full_cancellation():
    with pytest.raises(ValidationError):
        request(rows=[sheet()["rows"][0] | {"common_key": "synthetic-S99"}])
    with pytest.raises(ValidationError):
        request(cancellations="full_on_order_day")


def test_total_must_fit_the_generated_client_integer_range():
    rows = sheet()["rows"]
    rows[0]["total"] = 2**53 - 1
    assert request(rows=rows).limit(STORE) == "unavailable"
