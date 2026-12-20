"""DISC-01. Run explicitly against synthetic data, never against a store export."""

from dataclasses import replace
from datetime import datetime, time
from unittest.mock import Mock
from uuid import UUID

import pytest
from restaurant.integrations.public import PracticeInbox

from fixtures.closing.discovery import SEOUL, Order, comparison_scope

POS = Order(
    source="synthetic-pos",
    verified_key="synthetic-S01",
    total=24900,
    store=UUID(int=1),
    channel="baemin",
    at=datetime(2026, 1, 2, 0, 10, tzinfo=SEOUL),
    cutoff=time(3),
    basis="order_total_krw",
    discounts="no_discount",
    cancellations="no_cancellation",
)
APP = replace(POS, source="synthetic-channel", total=25300)


@pytest.mark.parametrize("channel", ["baemin", "coupang_eats", "yogiyo", "ddangyo"])
def test_mock_order_with_distinct_totals_and_no_real_writer(channel):
    pos, app = (replace(row, channel=channel) for row in (POS, APP))
    port = Mock()
    port.create.return_value = UUID(int=3)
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
    assert inbox.receive(UUID(int=2), channel, packet).status == "SCOPE"
    snapshot = port.create.call_args.args[2]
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
        dict(source=POS.source),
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
