"""Synthetic v1 inbox. No platform SDK, driver, database or real order service."""

import socket
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import UUID, uuid4

import pytest
from restaurant.integrations.public import PracticeInbox, Result

A, B = uuid4(), uuid4()


def sample(store=A, **changes):
    base = dict(
        store_id=str(store),
        channel="baemin",
        external_id="test_42",
        version=2,
        occurred_at="2026-01-01T12:00:00+09:00",
        total=6000,
        items=[
            dict(
                name="연습 피자",
                quantity=3,
                unit_price=2000,
                options=[dict(name="치즈", amount=500, quantity=2)],
            )
        ],
    )
    return base | changes


class FakeOrders:
    def __init__(self):
        self.writes = []
        self.lookups = []
        self.confirmed = {}
        self.drop = False

    def create(self, store, operation, order):
        self.writes.append((store, operation, order))
        self.confirmed[store, operation] = uuid4()
        if self.drop:
            raise TimeoutError
        return self.confirmed[store, operation]

    def lookup(self, store, operation):
        self.lookups.append((store, operation))
        return self.confirmed.get((store, operation))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("no network or device access")

    monkeypatch.setattr(socket, "socket", unexpected)
    monkeypatch.setattr("builtins.open", unexpected)


@pytest.mark.parametrize("channel", ["baemin", "coupang_eats", "yogiyo", "ddangyo"])
def test_snapshot_and_duplicate(channel):
    orders = FakeOrders()
    box = PracticeInbox(orders)
    payload = sample(channel=channel)
    first = box.receive(A, channel, payload)
    assert first.status == "ACCEPTED" and isinstance(first.order_id, UUID)
    assert (
        box.receive(A, channel, sample(channel=channel, occurred_at="2026-01-01T03:00:00Z"))
        == first
    )
    [(store, ref, order)] = orders.writes
    assert store == A and orders.confirmed[A, ref] == first.order_id
    assert order.channel == channel and order.total == 6000
    [item] = order.items
    [choice] = item.options
    assert (item.menu_item_id, item.name, item.unit_price, item.quantity, item.line_total) == (
        None,
        "연습 피자",
        2000,
        3,
        6000,
    )
    assert (choice.option_id, choice.name, choice.quantity, choice.amount, choice.price_rule) == (
        None,
        "치즈",
        2,
        500,
        "sum",
    )
    box.stop()
    assert box.receive(A, channel, sample(channel=channel, external_id="new")) == Result("STOPPED")
    assert box.linked(A, channel, "test_42") == first.order_id
    assert box.linked(B, channel, "test_42") is None


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {},
        sample(raw="private"),
        sample(total=True),
        sample(version="1"),
        sample(items=[]),
        sample(occurred_at="2026-01-01T03:00:00"),
        sample(occurred_at="1234567890"),
        sample(total=6001),
        sample(external_id="bad id"),
        sample(channel="pos"),
        sample(items=[dict(name="x\n", unit_price=6000, quantity=1, options=[])]),
        sample(
            items=[
                dict(
                    name="x",
                    unit_price=6000,
                    quantity=1,
                    options=[dict(name="x", amount=3001, quantity=2)],
                )
            ]
        ),
        sample(
            total=2147483648, items=[dict(name="x", unit_price=1073741824, quantity=2, options=[])]
        ),
    ],
)
def test_invalid_does_not_reserve_or_echo(bad):
    orders = FakeOrders()
    box = PracticeInbox(orders)
    assert box.receive(A, "baemin", bad) == Result("INVALID")
    assert orders.writes == orders.lookups == []
    assert box.receive(A, "baemin", sample()).status == "ACCEPTED"


def test_cross_store_stale_and_conflicting_inputs_cannot_create_or_read():
    orders = FakeOrders()
    box = PracticeInbox(orders)
    assert box.receive(A, "yogiyo", sample()) == Result("SCOPE")
    assert box.receive(B, "baemin", sample()) == Result("SCOPE")
    first = box.receive(A, "baemin", sample())
    assert box.receive(B, "baemin", sample(B)) == Result("SCOPE")
    assert box.receive(A, "baemin", sample(version=1)) == Result("STALE")
    older = sample(version=3, occurred_at="2026-01-01T02:59:59Z")
    assert box.receive(A, "baemin", older) == Result("STALE")
    assert box.receive(A, "baemin", sample(version=3)) == Result("CONFLICT")
    changed = sample()
    changed["items"][0]["name"] = "다른 메뉴"
    assert box.receive(A, "baemin", changed) == Result("CONFLICT")
    assert box.receive(A, "baemin", sample()) == first
    assert len(orders.writes) == 1 and not orders.lookups
    assert box.receive(B, "yogiyo", sample(B, channel="yogiyo")).order_id != first.order_id


def test_lost_response_only_reconciles_same_operation():
    orders = FakeOrders()
    orders.drop = True
    box = PracticeInbox(orders)
    assert box.receive(A, "baemin", sample()) == Result("UNKNOWN")
    [((store, ref), confirmed)] = orders.confirmed.items()
    orders.confirmed.clear()
    assert box.receive(B, "baemin", sample(B)) == Result("SCOPE")
    assert box.receive(A, "baemin", sample(version=3)) == Result("CONFLICT")
    assert box.receive(A, "baemin", sample()) == Result("UNKNOWN")
    orders.confirmed[store, ref] = confirmed
    assert box.receive(A, "baemin", sample()) == Result("ACCEPTED", confirmed)
    assert orders.lookups == [(A, ref)] * 2
    assert len(orders.writes) == 1


def test_simultaneous_delivery_reserves_before_create():
    started, release = Event(), Event()

    class Slow(FakeOrders):
        def create(self, *args):
            started.set()
            assert release.wait(3)
            return super().create(*args)

    orders = Slow()
    box = PracticeInbox(orders)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(box.receive, A, "baemin", sample())
        try:
            assert started.wait(2)
            assert box.receive(A, "baemin", sample()) == Result("BUSY")
        finally:
            release.set()
        assert future.result() == box.receive(A, "baemin", sample())
    assert len(orders.writes) == 1


def test_boundary_amount_and_case_sensitive_number():
    orders = FakeOrders()
    box = PracticeInbox(orders)
    item = dict(name="x", unit_price=2147483647, quantity=1, options=[])
    for key in ("A1", "a1"):
        packet = sample(external_id=key, total=2147483647, items=[item])
        assert box.receive(A, "baemin", packet).status == "ACCEPTED"
    assert len(orders.writes) == 2


def test_recovery_reuses_operation_including_ambiguous_results():
    orders = FakeOrders()
    orders.drop = True
    box = PracticeInbox(orders)
    assert box.receive(A, "baemin", sample()) == Result("UNKNOWN")
    operation = orders.writes[0][1]
    restored = box.restart()
    assert box.receive(A, "baemin", sample()).status == "STOPPED"
    assert restored.receive(B, "baemin", sample(B)).status == "SCOPE"
    assert restored.receive(A, "baemin", sample(version=3)).status == "CONFLICT"
    result = restored.receive(A, "baemin", sample())
    assert result == Result("ACCEPTED", orders.confirmed[A, operation])
    assert restored.restart().receive(A, "baemin", sample()) == result
    assert orders.lookups == [(A, operation)]
    assert len(orders.writes) == 1
    with pytest.raises(RuntimeError):
        box.restart()


def test_restart_during_create_fences_late_completion_and_never_recreates():
    ready, release = Event(), Event()

    class Slow(FakeOrders):
        def create(self, *args):
            ready.set()
            assert release.wait(5)
            return super().create(*args)

    orders = Slow()
    box = PracticeInbox(orders)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(box.receive, A, "baemin", sample())
        try:
            assert ready.wait(5)
            restored = box.restart()
            assert restored.receive(A, "baemin", sample()) == Result("UNKNOWN")
        finally:
            release.set()
        assert first.result() == Result("STOPPED")
    assert restored.linked(A, "baemin", "test_42") is None
    assert restored.receive(A, "baemin", sample()).status == "ACCEPTED"
    assert len(orders.writes) == 1
    assert orders.lookups == [(A, orders.writes[0][1])] * 2


def test_two_different_external_references_cannot_claim_the_same_order_after_restart():
    orders = FakeOrders()
    box = PracticeInbox(orders)
    first = box.receive(A, "baemin", sample())
    restored = box.restart()
    orders.create = lambda *_: first.order_id
    assert restored.receive(A, "baemin", sample(external_id="other")) == Result("CONFLICT")
    assert restored.linked(A, "baemin", "other") is None
    assert restored.linked(A, "baemin", "test_42") == first.order_id


def test_a_global_order_id_cannot_be_claimed_by_another_store():
    orders = FakeOrders()
    box = PracticeInbox(orders)
    first = box.receive(A, "baemin", sample())
    orders.create = lambda *_: first.order_id
    restored = box.restart()
    assert restored.receive(B, "yogiyo", sample(B, channel="yogiyo")) == Result("CONFLICT")
    assert restored.linked(A, "baemin", "test_42") == first.order_id
    assert restored.linked(B, "yogiyo", "test_42") is None
    assert restored.linked(A, "yogiyo", "test_42") is None


def test_reprint_and_manual_receipt_compare_only_the_original_operation():
    orders = FakeOrders()
    box = PracticeInbox(orders)
    original = box.receive(A, "baemin", sample())
    box = box.restart()
    key = (A, "baemin", "test_42")
    for scope in [(B, "baemin", "test_42"), (A, "yogiyo", "test_42"), (*key[:2], "other")]:
        assert box.reconcile(*scope, original.order_id) == Result("UNKNOWN")
    assert not orders.lookups
    assert box.linked(*key, original_order_id=original.order_id) == original.order_id
    assert box.reconcile(*key, uuid4()) == Result("CONFLICT")
    assert box.receive(A, "baemin", sample(), original_order_id=original.order_id) == original
    assert box.receive(
        A, "baemin", sample(external_id="other"), original_order_id=uuid4()
    ) == Result("UNKNOWN")
    [(_, operation, _)] = orders.writes
    assert orders.lookups == [(A, operation)] * 2
    orders.confirmed[A, operation] = uuid4()
    assert box.reconcile(*key, original.order_id) == Result("CONFLICT")
    assert box.linked(*key, original_order_id=original.order_id) is None
    del orders.confirmed[A, operation]
    assert box.reconcile(*key, original.order_id) == Result("UNKNOWN")
    assert box.linked(*key) == original.order_id
    assert len(orders.writes) == 1


def test_missing_original_cannot_fall_back_to_create_or_cached_link():
    orders = FakeOrders()
    box = PracticeInbox(orders)
    assert box.receive(A, "baemin", sample(), original_order_id=None) == Result("INVALID")
    assert not orders.writes
    box.receive(A, "baemin", sample())
    assert box.linked(A, "baemin", "test_42", original_order_id=None) is None


def test_display_number_does_not_identify_an_order():
    orders = FakeOrders()
    box = PracticeInbox(orders)
    one = sample(display_number="42")
    assert box.receive(A, "baemin", one).status == "ACCEPTED"
    assert box.receive(A, "baemin", one | {"display_number": "43"}).status == "ACCEPTED"
    assert box.receive(A, "baemin", one | {"external_id": "second"}).status == "ACCEPTED"
    del one["external_id"]
    assert box.receive(A, "baemin", one) == Result("REVIEW")
    assert box.receive(B, "baemin", one) == Result("SCOPE")
    assert len(orders.writes) == 2
