"""DISC-01. Run explicitly against synthetic data, never against a store export."""

from dataclasses import replace
from datetime import datetime, time
from unittest.mock import create_autospec
from uuid import UUID

import pytest
from restaurant.integrations.public import FakeOrderPort, PracticeInbox, Snapshot

from fixtures.closing.discovery import SEOUL, Order, assess, comparison_scope

POS = Order(
    source="synthetic-pos",
    verified_key="synthetic-S01",
    total=24900,
    store=UUID(int=1),
    channel="baemin",
    at=datetime(2026, 1, 2, 0, 10, tzinfo=SEOUL),
    cutoff=time(3),
    independent=True,
    permitted=True,
    requires_reentry=False,
    basis="order_total_krw",
    discounts="no_discount",
    cancellations="no_cancellation",
)
APP = replace(POS, source="synthetic-channel", total=25300)


@pytest.mark.parametrize("channel", ["baemin", "coupang_eats", "yogiyo", "ddangyo"])
def test_mock_order_with_distinct_totals_and_no_real_writer(channel):
    pos, app = (replace(row, channel=channel) for row in (POS, APP))
    received = []

    def capture(store: UUID, operation: UUID, order: Snapshot) -> UUID:
        received.append((store, order))
        return UUID(int=3)

    port = create_autospec(FakeOrderPort, instance=True, spec_set=True)
    port.create.side_effect = capture
    inbox = PracticeInbox(port)
    packet = dict(
        store_id=str(app.store),
        channel=channel,
        external_id=app.verified_key,
        version=1,
        occurred_at=app.at.isoformat(),
        total=app.total,
        items=[dict(name="합성 메뉴", quantity=1, options=[], unit_price=app.total)],
    )
    first = inbox.receive(app.store, channel, packet)
    assert first.status == "ACCEPTED"
    assert inbox.receive(app.store, channel, packet) == first
    port.create.assert_called_once()
    other_store = UUID(int=2)
    # 호출 매장과 패킷 매장이 다르다.
    assert inbox.receive(other_store, channel, packet).status == "SCOPE"
    # 기존 매장의 연결은 다른 매장에서 조회할 수 없다.
    assert inbox.linked(other_store, channel, app.verified_key) is None
    # 패킷 매장까지 바꿔도 기존 채널·외부 주문 키를 가져갈 수 없다.
    assert (
        inbox.receive(other_store, channel, dict(packet, store_id=str(other_store))).status
        == "SCOPE"
    )
    assert inbox.linked(app.store, channel, app.verified_key) == first.order_id
    port.create.assert_called_once()
    [(store, snapshot)] = received
    assert store == app.store
    other = replace(app, total=snapshot.total, at=snapshot.occurred_at, channel=snapshot.channel)
    assert comparison_scope(pos, other) == "order"
    assert other.total - pos.total == 400


@pytest.mark.parametrize("key", [None, "", "   "])
def test_no_trusted_key_even_when_amount_and_time_match(key):
    assert (
        comparison_scope(replace(POS, verified_key=key), replace(APP, total=POS.total)) == "totals"
    )


@pytest.mark.parametrize(
    "change",
    [
        dict(source="unknown"),
        dict(store=UUID(int=2)),
        dict(channel="yogiyo"),
        dict(basis="net_deposit"),
        dict(cancellations=None),
        dict(discounts=None),
        dict(cutoff=None),
        dict(cutoff=time(0)),
        dict(at=APP.at.replace(day=3)),
    ],
)
def test_not_comparable(change):
    assert comparison_scope(POS, replace(APP, **change)) == "hold"


def test_unknown_on_both_sides_is_not_evidence_of_agreement():
    assert comparison_scope(replace(POS, discounts=None), replace(APP, discounts=None)) == "hold"


def test_different_known_keys_cannot_identify_one_order():
    assert comparison_scope(POS, replace(APP, verified_key="synthetic-S02")) == "unmatched"


def test_store_cutoff_is_an_input_not_a_fixed_default():
    assert POS.business_day().isoformat() == "2026-01-01"
    assert (
        replace(POS, store=UUID(int=2), cutoff=time(0)).business_day().isoformat() == "2026-01-02"
    )
    assert replace(POS, cutoff=time(0, 10)).business_day().isoformat() == "2026-01-02"


def test_unspecified_store_rules_do_not_default_to_comparable():
    row = Order(
        source="synthetic-channel",
        verified_key="synthetic-S01",
        total=25300,
        store=POS.store,
        channel=POS.channel,
        at=POS.at,
        independent=True,
        permitted=True,
        requires_reentry=False,
    )
    assert comparison_scope(POS, row) == "hold"


@pytest.mark.parametrize("channel", ["", "unknown"])
def test_unknown_channel_on_both_sides_cannot_identify_one_order(channel):
    assert comparison_scope(replace(POS, channel=channel), replace(APP, channel=channel)) == "hold"


def test_unverified_code_is_not_an_input_field():
    with pytest.raises(TypeError):
        replace(POS, address="synthetic-S01")


def test_channel_without_key_cannot_use_pos_key():
    assert comparison_scope(POS, replace(APP, verified_key=None)) == "totals"


@pytest.mark.parametrize("copied", [True, False])
def test_same_source_or_reentry_prevents_even_totals(copied):
    other = replace(APP, verified_key=None)
    if copied:
        other = replace(other, source=POS.source)
    else:
        other = replace(other, requires_reentry=True)
    assert comparison_scope(POS, other) == "stop"


@pytest.mark.parametrize("field", ["independent", "permitted"])
@pytest.mark.parametrize("value", [None, False])
def test_both_sources_must_be_confirmed_in_the_demo(field, value):
    change = {field: value}
    expected = "stop" if value is False else "hold"
    assert comparison_scope(replace(POS, **change), APP) == expected
    assert comparison_scope(POS, replace(APP, **change)) == expected


@pytest.mark.parametrize(
    "change",
    [
        dict(discounts="before_discount"),
        dict(cancellations="partial_on_cancel_day"),
        dict(basis="net_deposit"),
        dict(channel="yogiyo"),
        dict(store=UUID(int=2)),
        dict(at=APP.at.replace(day=3)),
        dict(cutoff=time(0)),
        dict(total=None),
        dict(total=True),
        dict(total=-1),
        dict(at=APP.at.replace(tzinfo=None)),
    ],
)
def test_missing_key_never_bypasses_comparison_rules(change):
    assert comparison_scope(replace(POS, verified_key=None), replace(APP, **change)) == "hold"


def test_even_matching_net_deposits_are_not_order_totals():
    assert (
        comparison_scope(replace(POS, basis="net_deposit"), replace(APP, basis="net_deposit"))
        == "hold"
    )


def test_explicit_synthetic_rules_allow_only_like_for_like_precomputed_totals():
    rules = dict(discounts="after_store_discount", cancellations="partial_on_order_day")
    pos = replace(POS, **rules, verified_key=None)
    other = replace(APP, **rules)
    assert comparison_scope(pos, other) == "totals"
    assert other.total - pos.total == 400
    assert comparison_scope(pos, replace(other, discounts="after_platform_coupon")) == "hold"
    assert comparison_scope(pos, replace(other, cancellations="partial_on_cancel_day")) == "hold"


def test_cutoff_is_inclusive_and_applies_after_converting_to_seoul():
    before = datetime.fromisoformat("2026-01-01T17:59:59+00:00")
    boundary = datetime.fromisoformat("2026-01-01T18:00:00+00:00")
    assert comparison_scope(replace(POS, at=before), replace(APP, at=boundary)) == "hold"
    assert comparison_scope(replace(POS, at=boundary), replace(APP, at=boundary)) == "order"


@pytest.mark.parametrize("key", ["unknown-code", " synthetic-S01", "synthetic-S01 "])
def test_unverified_or_malformed_codes_are_not_order_links(key):
    assert (
        comparison_scope(replace(POS, verified_key=key), replace(APP, verified_key=key)) == "hold"
    )


def test_missing_reentry_status_is_not_a_permission():
    assert comparison_scope(replace(POS, requires_reentry=None), APP) == "hold"


@pytest.mark.parametrize("field", ["discounts", "cancellations"])
def test_same_unknown_adjustment_rule_does_not_allow_totals(field):
    change = {field: "unknown", "verified_key": None}
    assert comparison_scope(replace(POS, **change), replace(APP, **change)) == "hold"


@pytest.mark.parametrize(
    ("change", "decision", "reason"),
    [
        (dict(source=POS.source), "stop", "duplicate_source"),
        (dict(independent=False), "stop", "duplicate_source"),
        (dict(permitted=False), "stop", "not_permitted"),
        (dict(requires_reentry=True), "stop", "reentry"),
        (dict(permitted=None), "hold", "permission"),
        (dict(store=UUID(int=2)), "hold", "store"),
        (dict(channel="yogiyo"), "hold", "channel"),
        (dict(at=APP.at.replace(day=3)), "hold", "business_day"),
        (dict(cutoff=time(0)), "hold", "cutoff"),
        (dict(basis="net_deposit"), "hold", "basis"),
    ],
)
def test_demo_decision_explains_why_no_comparison_is_possible(change, decision, reason):
    result = assess(POS, replace(APP, **change))
    assert (result.scope, result.reason) == (decision, reason)


@pytest.mark.parametrize("discounts", ["after_store_discount", "after_platform_coupon"])
@pytest.mark.parametrize("cancellations", ["partial_on_order_day", "partial_on_cancel_day"])
def test_demo_has_no_preferred_discount_payer_or_cancellation_date(discounts, cancellations):
    rules = dict(discounts=discounts, cancellations=cancellations)
    pos, app = replace(POS, **rules), replace(APP, **rules)
    assert comparison_scope(pos, app) == "order"
    assert comparison_scope(replace(pos, verified_key=None), app) == "totals"


@pytest.mark.parametrize("cutoff", [time(3, 0, 1), time(3, 0, 0, 1)])
def test_matching_subminute_cutoffs_are_not_valid_store_settings(cutoff):
    result = assess(replace(POS, cutoff=cutoff), replace(APP, cutoff=cutoff))
    assert result.scope == "hold"
    assert result.reason == "cutoff"
