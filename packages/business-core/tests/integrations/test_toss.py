"""Synthetic POS slips and payment references, without any vendor connection."""

import json
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import ValidationError
from restaurant.integrations.public import toss

DATA = Path(__file__).resolve().parents[4] / "fixtures" / "mvp"
SHIFT = json.loads((DATA / "shift.json").read_text())
OPS = json.loads((DATA / "operations.json").read_text())
A, B = UUID(SHIFT["store_id"]), UUID(SHIFT["other_store_id"])


def ledger(ref="hall", **changes):
    raw = SHIFT["pos"][ref]
    return toss.LedgerOrder.model_validate(
        dict(
            {
                "store_id": A,
                "id": raw["id"],
                "items": raw["request"]["items"],
                "source": raw["source"],
                "channel": "pos",
                "platform_prepaid": False,
                "total_krw": raw["total_krw"],
            },
            **changes,
        )
    )


def notice(order, *, pos=None, pay=None):
    return toss.Notice(
        pos=toss.PosSlip.model_validate(
            dict(
                {
                    "store_id": A,
                    "order_id": order.id,
                    "items": order.items,
                    "pos_ref": "synthetic-1",
                    "total_krw": order.total_krw,
                },
                **(pos or {}),
            )
        ),
        pay=toss.PaymentRef.model_validate(
            dict(
                {
                    "store_id": A,
                    "pos_ref": "synthetic-1",
                    "transaction_ref": "mock-sale-1",
                    "total_krw": order.total_krw,
                },
                **(pay or {}),
            )
        ),
    )


def test_six_and_shift_match_once_without_touching_sales():
    order = ledger()
    before = order.model_dump()
    case = next(
        c
        for c in json.loads((DATA / "six.json").read_text())["cases"]
        if c["reference"]["target"]["kind"] == "toss"
    )
    records = [
        notice(order, pay={"transaction_ref": r["transaction"], "total_krw": r["amount"]})
        for r in OPS["toss"]
        if r["ref"] == "hall"
    ]
    assert str(order.id) == case["reference"]["target"]["order_id"]
    assert records[0].pay.transaction_ref == case["reference"]["target"]["transaction_ref"]
    results = toss.compare_batch(A, (order,), tuple(records))
    assert [r.status for r in results] == ["matched", "duplicate"]
    assert order.model_dump() == before
    assert all(set(vars(r)) == {"status", "reason"} for r in results)


@pytest.mark.parametrize("channel", ["baemin", "coupang_eats", "yogiyo", "ddangyo"])
def test_app_pickup_never_matches_even_at_same_amount(channel):
    row = ledger("phone", channel=channel)
    assert toss.compare_batch(A, (row,), (notice(row),))[0].status == "excluded"


@pytest.mark.parametrize(
    "changes, status",
    [
        ({"channel": None}, "unknown"),
        ({"channel": "other"}, "unknown"),
        ({"source": None}, "unknown"),
        ({"source": "app"}, "unknown"),
        ({"platform_prepaid": True}, "excluded"),
        ({"platform_prepaid": None}, "unknown"),
        ({"store_id": B}, "unknown"),
    ],
)
def test_untrusted_origin(changes, status):
    order = ledger(**changes)
    assert toss.compare_batch(A, (order,), (notice(order),))[0].status == status


@pytest.mark.parametrize(
    "pos,pay,status,reason",
    [
        ({"store_id": B}, {}, "excluded", "wrong_store"),
        ({}, {"store_id": B}, "excluded", "wrong_store"),
        ({"order_id": None}, {}, "unknown", "missing_key"),
        ({"pos_ref": None}, {}, "unknown", "missing_key"),
        ({}, {"transaction_ref": None}, "unknown", "missing_key"),
        ({}, {"pos_ref": None}, "unknown", "missing_key"),
        ({}, {"pos_ref": "other"}, "different", "pos_reference"),
        ({"total_krw": 27900}, {}, "different", "amount"),
        ({}, {"total_krw": 27900}, "different", "amount"),
    ],
)
def test_independent_checks(pos, pay, status, reason):
    order = ledger()
    [result] = toss.compare_batch(A, (order,), (notice(order, pos=pos, pay=pay),))
    assert result == toss.Result(status, reason)


def test_phone_takeout_and_mismatched_fixture():
    order = ledger("phone")
    assert toss.compare_batch(A, (order,), (notice(order),))[0].status == "matched"
    sale = next(r for r in OPS["toss"] if r["ref"] == "phone")
    wrong = notice(order, pay={"transaction_ref": sale["transaction"], "total_krw": sale["amount"]})
    assert toss.compare_batch(A, (order,), (wrong,))[0].reason == "amount"


def test_option_order_ignored_but_items_quantities_and_free_options_matter():
    order = ledger()
    [line] = [i.model_dump() for i in order.items]

    def check(**updates):
        slip = notice(order, pos={"items": [dict(line, **updates)]})
        return toss.compare_batch(A, (order,), (slip,))[0]

    assert check(options=line["options"][::-1]).status == "matched"
    assert check(quantity=2).reason == "items"
    assert check(menu_item_id=ledger("phone").items[0].menu_item_id).reason == "items"
    assert check(options=line["options"][1:]).reason == "items"
    assert check(options=[dict(o, quantity=2) for o in line["options"]]).reason == "items"


def test_conflicting_links_never_pick_a_winner():
    order = ledger()
    a = notice(order)
    for b in (notice(order, pay={"transaction_ref": "other"}), notice(ledger("phone"))):
        for batch in ((a, b), (b, a)):
            assert [r.reason for r in toss.compare_batch(A, (order,), batch)] == [
                "conflicting_references"
            ] * 2
    # An unrelated POS slip claims the same Pay-side POS key.
    other = notice(ledger("phone"), pos={"pos_ref": "other"}, pay={"transaction_ref": "second"})
    assert all(r.status == "unknown" for r in toss.compare_batch(A, (order,), (a, other)))
    assert toss.compare_batch(A, (order, order), (a,))[0].status == "unknown"


def test_invalid_input_fails_closed():
    with pytest.raises(ValidationError):
        notice(ledger(), pay={"transaction_ref": " "})
    with pytest.raises(ValidationError):
        notice(ledger(), pay={"total_krw": True})
    with pytest.raises(ValidationError):
        notice(ledger(), pos={"items": []})


@pytest.mark.parametrize("origin", [{"channel": "baemin"}, {"platform_prepaid": True}])
@pytest.mark.parametrize("pay", [{"transaction_ref": None}, {"pos_ref": "other"}])
def test_platform_is_excluded_before_reference_comparison(origin, pay):
    order = ledger(**origin)
    [result] = toss.compare_batch(A, (order,), (notice(order, pay=pay),))
    assert result == toss.Result("excluded", "platform")


def test_reordered_replay_is_the_same_notice():
    order = ledger()
    [item] = [line.model_dump() for line in order.items]
    item["options"] = item["options"][::-1]
    replay = notice(order, pos={"items": [item]})
    batch = toss.compare_batch(A, (order,), (notice(order), replay))
    assert [r.status for r in batch] == ["matched", "duplicate"]
