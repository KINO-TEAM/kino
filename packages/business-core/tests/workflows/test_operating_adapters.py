"""No network, device, database or vendor credentials."""

from dataclasses import replace
from datetime import date
from uuid import UUID

import pytest
from restaurant.integrations.public import links
from restaurant.workflows.operating_adapters import VerifiedOrder

A, B, SHOP, ORDER, SIGNAL, DEVICE = (UUID(int=i) for i in range(1, 7))
DAY = date(2026, 12, 27)
SOURCE = links.Source(A, "baemin", "sample-1", SHOP, DAY)
LINK = links.Link(SOURCE, ORDER, 1)


@pytest.mark.parametrize("channel", ["baemin", "coupang_eats", "yogiyo", "ddangyo"])
def test_responsibility_selects_one_destination_independent_of_app(channel):
    link = replace(LINK, source=replace(SOURCE, channel=channel))
    assert VerifiedOrder(link, "delivery", "platform").destination == channel
    assert VerifiedOrder(link, "delivery", "store").destination == "agency"
    assert VerifiedOrder(link, "takeout", "customer").destination == channel


@pytest.mark.parametrize(
    "kind,owner", [("dine_in", "customer"), ("delivery", ""), ("pickup", "store")]
)
def test_missing_or_unsupported_responsibility_never_defaults_to_platform(kind, owner):
    with pytest.raises(ValueError):
        VerifiedOrder(LINK, kind, owner)


@pytest.mark.parametrize(
    "answer, sent, checked",
    [
        ("confirmed", "confirmed", "confirmed"),
        ("not_delivered", "retry", "retry"),
        ("unknown", "unknown", "manual"),
        ("unrecognized", "unknown", "manual"),
        (None, "unknown", "manual"),
    ],
)
def test_only_correlated_definite_non_delivery_allows_retry(answer, sent, checked):
    from restaurant.workflows.operating_adapters import Acknowledgement, Dispatch, Endpoint

    job = Dispatch(A, SIGNAL, ORDER, 1, "baemin", DEVICE, SOURCE)

    def respond(request):
        assert request == job
        return Acknowledgement(A, DEVICE, SIGNAL, ORDER, answer)

    endpoint = Endpoint(A, "baemin", DEVICE, respond, respond)
    assert endpoint.invoke(job, lookup=False) == sent
    assert endpoint.invoke(job, lookup=True) == checked


def test_lost_or_foreign_ack_does_not_confirm_and_lookup_never_sends(caplog):
    from restaurant.workflows.operating_adapters import Acknowledgement, Dispatch, Endpoint

    job = Dispatch(A, SIGNAL, ORDER, 1, "baemin", DEVICE, SOURCE)
    calls = []

    def send(request):
        calls.append(request)
        raise TimeoutError("SYNTHETIC-PRIVATE")

    ack = Acknowledgement(A, DEVICE, SIGNAL, ORDER, "confirmed")
    endpoint = Endpoint(A, "baemin", DEVICE, send, lambda request: ack)
    assert endpoint.invoke(job, lookup=False) == "unknown"
    assert endpoint.invoke(job, lookup=True) == "confirmed"
    for field in ("store", "endpoint", "key", "entity"):
        other = replace(ack, **{field: B})
        bad = replace(endpoint, check=lambda request, other=other: other)
        assert bad.invoke(job, lookup=True) == "manual"
    assert calls == [job]
    assert "SYNTHETIC-PRIVATE" not in caplog.text


def test_print_requires_device_evidence_and_never_automatically_reprints():
    from restaurant.workflows.operating_adapters import Acknowledgement, Dispatch, Endpoint

    job = Dispatch(A, SIGNAL, ORDER, 1, "bridge", DEVICE, None)
    for status, expected in (
        ("printed", "confirmed"),
        ("not_delivered", "manual"),
        ("confirmed", "unknown"),
    ):

        def reply(request, status=status):
            return Acknowledgement(A, DEVICE, SIGNAL, ORDER, status)

        device = Endpoint(A, "bridge", DEVICE, reply, reply)
        assert device.invoke(job, lookup=False) == expected
        assert device.invoke(replace(job, endpoint=B), lookup=False) == "manual"


def test_no_registration_without_explicit_configuration():
    from restaurant.workflows.operating_adapters import StoreAdapters

    adapters = StoreAdapters(None)
    assert adapters.routes(tuple) == ()
    with pytest.raises(PermissionError):
        adapters.receive(object(), "first")


def test_toss_batch_requires_same_store_strict_normalized_notices_and_verified_origin():
    from restaurant.integrations.public import toss
    from restaurant.workflows.operating_toss import DirectOrder, TossBatch, TossReader

    with pytest.raises(PermissionError):
        TossReader(None).compare()
    with pytest.raises(ValueError):
        DirectOrder(A, ORDER, 1, "unverified")
    pos = toss.PosSlip(
        store_id=A,
        order_id=ORDER,
        pos_ref="pos1",
        total_krw=100,
        items=(toss.Item(menu_item_id=SHOP, quantity=1, options=()),),
    )
    pay = toss.PaymentRef(store_id=A, pos_ref="pos1", transaction_ref="pay1", total_krw=100)
    batch = TossBatch((toss.Notice(pos=pos, pay=pay),), (), (DirectOrder(A, ORDER, 1, "phone"),))
    batch.validate(A)
    with pytest.raises(PermissionError):
        batch.validate(B)
    with pytest.raises(PermissionError):
        replace(
            batch, notices=(toss.Notice(pos=pos, pay=pay.model_copy(update={"store_id": B})),)
        ).validate(A)
    with pytest.raises(PermissionError):
        replace(batch, notices=({"memo": "SYNTHETIC-PRIVATE"},)).validate(A)


@pytest.mark.parametrize(
    "wrong", [None, replace(SOURCE, store=B), replace(SOURCE, channel="yogiyo")]
)
def test_platform_job_without_exact_scope_cannot_reach_sdk(wrong):
    from restaurant.workflows.operating_adapters import Dispatch, Endpoint

    calls = []
    job = Dispatch(A, SIGNAL, ORDER, 1, "baemin", DEVICE, wrong)
    endpoint = Endpoint(A, "baemin", DEVICE, calls.append, calls.append)
    assert endpoint.invoke(job, lookup=False) == "manual"
    assert endpoint.invoke(job, lookup=True) == "manual"
    assert not calls


def test_missing_or_wrong_verified_input_never_reaches_current_snapshot_or_logs_raw(caplog):
    from types import SimpleNamespace

    from restaurant.workflows.operating_adapters import StoreAdapters

    calls = []

    def failure(store, raw):
        raise ValueError(raw)

    alien = replace(LINK, source=replace(SOURCE, store=B))
    for verify in (
        failure,
        lambda *args: None,
        lambda *args: VerifiedOrder(alien, "delivery", "platform"),
    ):
        adapter = StoreAdapters(
            SimpleNamespace(store=A),
            allow=lambda *args: True,
            verify=verify,
            current=lambda *args: calls.append(args),
        )
        with pytest.raises(PermissionError) as exc:
            adapter.receive("SYNTHETIC-PRIVATE", "one")
        assert "SYNTHETIC-PRIVATE" not in str(exc.value) + caplog.text
    assert not calls
