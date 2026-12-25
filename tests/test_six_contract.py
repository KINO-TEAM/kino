"""The same inputs are replayable by both the POS and the assistant, without a database."""

import json
from pathlib import Path
from uuid import UUID

import pytest
from kino_contracts.six import Evidence, Reference, compare_reference
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "mvp"


def data(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


SHIFT = data("shift.json")
OPS = data("operations.json")
STORE = UUID(SHIFT["store_id"])
CASES = data("six.json")["cases"]


def compare(case, *, store=STORE, actual=None):
    requested = Reference.model_validate(case["reference"])
    observed = Evidence.model_validate(case["evidence"]) if actual is None else actual
    return compare_reference(requested, observed, authenticated_store=store)


@pytest.mark.parametrize("case", CASES, ids=lambda item: item["reference"]["target"]["kind"])
def test_shared_examples_are_read_only(case):
    ref = Reference.model_validate(case["reference"])
    assert Reference.model_validate_json(ref.model_dump_json()) == ref
    assert compare(case).model_dump(mode="json") == case["expected"]
    assert compare(case, store=UUID(SHIFT["other_store_id"])).reason == "wrong_store"
    wrong_store = case["reference"] | {"store_id": SHIFT["other_store_id"]}
    assert compare(case | {"reference": wrong_store}).reason == "wrong_store"
    stale = case["reference"] | {"version": ref.version + 1}
    assert compare(case | {"reference": stale}).reason == "stale_version"
    assert compare(case, actual=Evidence(source="unavailable")).status == "unknown"


def test_examples_map_to_existing_mock_inputs():
    refs = {c["reference"]["target"]["kind"]: c["reference"] for c in CASES}
    assert len(refs) == len(CASES) == 6
    assert refs["kitchen"]["target"]["order_id"] == SHIFT["external"]["baemin"]["id"]
    alert = next(r for r in OPS["reservations"] if r["job"] == OPS["expected_jobs"][0])
    assert refs["reservation"]["version"] == alert["version"]
    assert refs["reservation"]["target"]["order_id"] == SHIFT["pos"][alert["ref"]]["id"]
    assert refs["price"]["version"] == OPS["price_preview"]["revision"]
    assert (
        refs["price"]["target"]["menu_item_id"]
        == (SHIFT["pos"]["hall"]["request"]["items"][0]["menu_item_id"])
    )
    assert refs["inventory"]["target"]["recipe_version"] == SHIFT["recipe_version"]
    assert refs["toss"]["target"]["order_id"] == SHIFT["pos"]["hall"]["id"]
    assert refs["toss"]["target"]["transaction_ref"] in OPS["expected_matches"]
    assert refs["load"]["target"]["business_date"] == SHIFT["business_date"]


@pytest.mark.parametrize("signal", SHIFT["observations"])
def test_print_popup_and_reprint_are_not_acceptance(signal):
    observed = Evidence(source=signal["signal"])
    assert compare(CASES[0], actual=observed).status == "unknown"
    with pytest.raises(ValidationError):
        Evidence(source=signal["signal"], current=CASES[0]["reference"])


def test_source_must_correspond_to_domain_and_target():
    kitchen = CASES[0]
    current = kitchen["reference"]
    with pytest.raises(ValidationError):
        Evidence(source="catalog", current=current)
    with pytest.raises(ValidationError):
        Evidence(source="accepted_order")
    other = current["target"] | {"order_id": SHIFT["pos"]["hall"]["id"]}
    assert compare(kitchen | {"reference": current | {"target": other}}).reason == "wrong_target"
    assert compare(CASES[1] | {"reference": current}).reason == "wrong_target"


@pytest.mark.parametrize("version", [True, 0, -1, "1", 1.0])
def test_reference_rejects_ambiguous_input(version):
    with pytest.raises(ValidationError):
        Reference.model_validate(CASES[0]["reference"] | {"version": version})


def test_no_action_or_other_channel_can_be_smuggled_in():
    price = next(c for c in CASES if c["reference"]["target"]["kind"] == "price")
    ref = price["reference"]
    with pytest.raises(ValidationError):
        Reference.model_validate(ref | {"approved": True})
    altered = ref | {"target": ref["target"] | {"channel": "baemin"}}
    assert compare(price | {"reference": altered}).status == "rejected"
    with pytest.raises(ValidationError):
        Reference.model_validate(ref | {"target": ref["target"] | {"order_id": str(STORE)}})


@pytest.mark.parametrize("case", CASES, ids=lambda item: item["reference"]["target"]["kind"])
def test_foreign_snapshot_never_leaks_target_or_version(case):
    altered = case["reference"] | {"store_id": SHIFT["other_store_id"], "version": 999}
    actual = Evidence.model_validate(case["evidence"] | {"current": altered})
    assert compare(case, actual=actual).model_dump() == {
        "status": "rejected",
        "reason": "wrong_store",
    }


def test_previous_reservation_version_and_unknown_cannot_become_active():
    case = next(c for c in CASES if c["reference"]["target"]["kind"] == "reservation")
    earlier = case["reference"] | {"version": OPS["reservations"][0]["version"]}
    assert compare(case | {"reference": earlier}).reason == "stale_version"
    assert compare(case, actual=Evidence(source="unavailable")).reason == "unconfirmed"
