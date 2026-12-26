from dataclasses import replace

import pytest

from fixtures.channel_replay import CASES, rehearse


@pytest.mark.parametrize(
    "channel,name,qty,option,delta,total",
    [
        ("baemin", "치즈", 2, "치즈 추가", 1000, 20000),
        ("coupang_eats", "포테이토", 1, "라지", 2000, 17000),
        ("yogiyo", "페퍼로니", 3, "올리브", 500, 34500),
        ("ddangyo", "불고기", 1, "치즈 크러스트", 3000, 19000),
    ],
)
def test_each_channel_checks_its_own_acceptance_detail_and_destination(
    channel, name, qty, option, delta, total
):
    case = CASES[channel]
    for signal in ("new", "receipt", "reprint", "unknown"):
        result = rehearse(channel, case, signal=signal, supported=True)
        assert result.channel == channel and result.accepted is None and not result.attempts
    result = rehearse(channel, case, signal="accepted", supported=True, outcome="confirmed")
    assert result.accepted == case.order
    assert result.channel == result.destination == channel
    assert result.status == "sent" and result.attempts == ("confirmed",)
    assert result.detail.channel == channel and result.detail.total == total
    [line] = result.detail.items
    [extra] = line.options
    assert (line.name, line.quantity, extra.name, extra.amount) == (name, qty, option, delta)
    assert result.writes == 1


@pytest.mark.parametrize("channel", ["baemin", "coupang_eats", "yogiyo", "ddangyo"])
def test_manual_fallback_is_scoped_and_never_sends_unapproved_orders(channel):
    case = CASES[channel]
    for support, status in [(False, "unsupported"), (None, "unverified")]:
        stopped = rehearse(channel, case, signal="accepted", supported=support)
        assert stopped.status == status and stopped.channel == channel
        assert stopped.manual and stopped.writes == 0 and not stopped.attempts
    lost = rehearse(channel, case, signal="accepted", supported=True, outcome="lost")
    assert lost.manual and lost.status == "unknown" and lost.attempts == ("lost",)
    denied = rehearse(channel, case, signal="accepted", supported=True, outcome="denied")
    assert denied.manual and denied.status == "manual" and denied.attempts == ("denied",)
    invalid = rehearse(
        channel, replace(case, total=case.total + 1), signal="accepted", supported=True
    )
    assert invalid.manual and invalid.status == "INVALID" and invalid.writes == 0
    other = next(c for c in CASES.values() if c.channel != channel)
    assert rehearse(channel, other, signal="accepted", supported=True).status == "SCOPE"


def test_missing_reply_is_never_confirmation_and_foreign_order_is_not_relabelled():
    case = CASES["baemin"]
    result = rehearse("baemin", case, signal="accepted", supported=True)
    assert result.manual and result.status == "unknown"
    copied = replace(CASES["ddangyo"], channel="baemin")
    assert rehearse("baemin", copied, signal="accepted", supported=True).status == "SCOPE"
