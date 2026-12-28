"""Run only through the isolated PostgreSQL test suite."""

from collections import namedtuple
from dataclasses import replace
from uuid import UUID

import pytest
from restaurant.integrations.public import links
from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows.operating_adapters import (
    Acknowledgement,
    Endpoint,
    StoreAdapters,
    VerifiedOrder,
)
from restaurant.workflows.slips import Issue
from restaurant.workflows.ticket import Action
from sqlalchemy import text

from .test_operations_db import ops as ops
from .test_operations_db import seed

pytestmark = pytest.mark.integration
Route = namedtuple("Route", "topic consumer send check")
Signal = namedtuple("Signal", "store id topic entity version")
SHOP, DEVICE, OTHER = (UUID(int=i) for i in range(101, 104))


def signal(session, topic):
    with session._open() as (_, tx):
        row = tx.db.execute(
            text(
                "SELECT store_id, signal_id, topic, entity, version FROM kino_ops.signals "
                "WHERE store_id=:s AND topic=:t AND NOT retired"
            ),
            dict(s=session.store, t=topic),
        ).one()
        return Signal(*row)


@pytest.fixture
def prepared(ops):
    session, order = ops
    seed(session)
    sale = session.prepare(order).sale
    source = links.Source(session.store, "baemin", "sample-1", SHOP, sale.bill.order_day)
    return session, VerifiedOrder(links.Link(source, order, 1), "delivery", "store")


def test_external_receive_is_scoped_replayed_and_never_overwrites_responsibility(prepared):
    session, observed = prepared
    adapter = StoreAdapters(
        session,
        allow=lambda *args: True,
        verify=lambda s, raw: observed,
        current=lambda s, order: observed,
    )
    assert adapter.receive(b"synthetic", "one") == observed.link
    assert replace(adapter).receive(b"synthetic", "one") == observed.link
    assert adapter.receive(b"synthetic", "two", reprint=True) == observed.link
    assert signal(session, "external.linked").entity == observed.link.order
    for invalid in [
        replace(observed, owner="platform"),
        replace(observed, link=replace(observed.link, version=2)),
        replace(observed, link=replace(observed.link, order=OTHER)),
        replace(
            observed, link=replace(observed.link, source=replace(observed.link.source, store=OTHER))
        ),
    ]:

        def read(*args, row=invalid):
            return row

        with pytest.raises((PermissionError, BusinessRejected)):
            replace(adapter, verify=read, current=read).receive(b"synthetic", "other")
    assert adapter.receive(b"synthetic", "one") == observed.link


@pytest.mark.parametrize("owner, destination", [("store", "agency"), ("platform", "baemin")])
def test_ready_lost_response_restarts_with_same_endpoint_and_key_outside_lock(
    prepared, owner, destination
):
    session, observed = prepared
    observed = replace(observed, owner=owner)
    order = observed.link.order
    calls = []

    def send(job):
        # A new connection must be able to acquire the same store advisory lock.
        assert session.read(order).ticket.state == "done"
        calls.append(job)
        raise TimeoutError

    def check(job):
        assert job == calls[0]
        return Acknowledgement(job.store, DEVICE, job.key, job.entity, "confirmed")

    endpoint = Endpoint(session.store, destination, DEVICE, send, check)
    adapter = StoreAdapters(
        session,
        allow=lambda *args: True,
        verify=lambda *args: observed,
        current=lambda *args: observed,
        bind=lambda *args: endpoint,
    )
    adapter.receive(b"synthetic", "one")
    session.start(order, 1, "start")
    session.kitchen(Action(session.store, order, 2, "insert", revision=1), "insert")
    session.kitchen(Action(session.store, order, 3, "staff", revision=1), "staff")
    event = signal(session, "order.ready")
    route = adapter.routes(Route)[0]
    assert route.send(event._replace(store=OTHER)) == "manual"
    assert route.send(event._replace(id=OTHER)) == "manual"
    alternate = "store" if owner == "platform" else "platform"
    changed = replace(adapter, current=lambda *args: replace(observed, owner=alternate))
    assert changed.routes(Route)[0].send(event) == "manual"
    assert not calls
    assert route.send(event) == "unknown"
    assert calls[0].key == event.id
    assert calls[0].destination == destination
    assert calls[0].source == (observed.link.source if owner == "platform" else None)
    assert changed.routes(Route)[0].check(event) == "manual"
    assert replace(adapter).routes(Route)[0].check(event) == "confirmed"
    moved = replace(adapter, bind=lambda *args: replace(endpoint, id=OTHER))
    assert moved.routes(Route)[0].send(event) == "manual"
    assert len(calls) == 1


def test_bridge_checks_original_copy_and_registration_without_a_second_print(prepared):
    session, observed = prepared
    session = replace(session, can_issue=lambda ctx: True)
    order = observed.link.order
    slip = session.issue(Issue(session.store, order, "kitchen"), "issue")
    event = signal(session, "receipt.print")
    calls = []

    def send(job):
        calls.append(job)
        raise TimeoutError

    def check(job):
        return Acknowledgement(session.store, DEVICE, event.id, slip.id, "printed")

    endpoint = Endpoint(session.store, "bridge", DEVICE, send, check)
    adapter = StoreAdapters(session, allow=lambda *args: True, bind=lambda *args: endpoint)
    route = adapter.routes(Route)[0]
    assert route.check(event) == "manual"
    assert route.send(event) == "unknown"
    assert route.send(event) == "manual"
    moved = replace(adapter, bind=lambda *args: replace(endpoint, id=OTHER))
    assert moved.routes(Route)[0].check(event) == "manual"
    assert route.check(event) == "confirmed"
    assert len(calls) == 1 and calls[0].entity == slip.id
    assert session.slips(order) == (slip,)


def test_toss_reads_real_sale_and_bill_once_per_order_and_excludes_linked_platform(prepared):
    from restaurant.integrations.public import toss
    from restaurant.orders.public import Confirmation
    from restaurant.workflows.operating_toss import DirectOrder, TossBatch, TossReader
    from restaurant.workflows.toss_collections import Binding

    session, observed = prepared
    store, order = session.store, observed.link.order
    sale = session.read(order).sale
    session = replace(session, can_collect=lambda ctx, cmd: True)
    session.collect(
        Confirmation(
            store,
            order,
            DEVICE,
            1,
            sale.bill.order_day,
            "external_card",
            sale.order.total,
            True,
            displayed_total=sale.order.total,
        ),
        "collect",
    )
    before = session.read(order)
    item = sale.order.snapshot.items[0]
    line = toss.Item(menu_item_id=item.menu_item_id, quantity=item.quantity, options=())
    pos = toss.PosSlip(
        store_id=store, order_id=order, pos_ref="pos1", total_krw=41800, items=(line,)
    )
    pay = toss.PaymentRef(store_id=store, pos_ref="pos1", transaction_ref="pay1", total_krw=41800)
    notice = toss.Notice(pos=pos, pay=pay)
    batch = TossBatch(
        (notice, notice),
        (Binding(store, order, DEVICE, "pay1"),),
        (DirectOrder(store, order, 1, "counter"),),
    )
    reader = TossReader(session, allow=lambda ctx: True, read=lambda s: batch)
    report = reader.compare()
    assert report.counts == {"matched": 1, "duplicate": 1}
    assert report.matched_krw == 41800
    assert session.read(order) == before
    StoreAdapters(
        session,
        allow=lambda *args: True,
        verify=lambda *args: observed,
        current=lambda *args: observed,
    ).receive(b"sample", "linked")
    assert reader.compare().counts == {"platform": 2}
    assert session.read(order) == before


def test_rejected_actor_and_missing_membership_do_not_call_the_provider(prepared):
    from restaurant.access.public import AuthenticatedUser, StoreNotFoundError

    session, observed = prepared
    calls = []
    adapter = StoreAdapters(
        session,
        allow=lambda *args: False,
        verify=lambda *args: observed,
        current=lambda *args: calls.append(args),
    )
    with pytest.raises(PermissionError):
        adapter.receive(b"sample", "blocked")
    other = replace(session, user=AuthenticatedUser(OTHER))
    with pytest.raises(StoreNotFoundError):
        replace(adapter, ops=other, allow=lambda *args: True).receive(b"sample", "blocked")
    assert not calls


def test_worker_dispatch_and_reconciliation_survive_api_restart(prepared):
    from datetime import timedelta

    from restaurant.shared.clock import utc_now
    from restaurant.workflows.relay import Relay, Route, Worker

    session, row = prepared
    order = row.link.order
    log = []

    def send(job):
        log.append(job)
        raise TimeoutError

    def check(job):
        assert log == [job]
        return Acknowledgement(job.store, DEVICE, job.key, job.entity, "confirmed")

    def routes(ops):
        return StoreAdapters(
            ops,
            allow=lambda *args: True,
            verify=lambda *args: row,
            current=lambda *args: row,
            bind=lambda *args: Endpoint(ops.store, row.destination, DEVICE, send, check),
        )

    adapter = routes(session)
    adapter.receive(b"synthetic", "one")
    session.start(order, 1, "start")
    session.kitchen(Action(session.store, order, 2, "insert", revision=1), "insert")
    session.kitchen(Action(session.store, order, 3, "staff", revision=1), "staff")
    assert Worker(session, adapter.routes(Route)).tick().outcomes == ("unknown",)
    later = replace(session, clock=lambda: utc_now() + timedelta(seconds=40))
    targets = routes(later).routes(Route)
    assert Worker(later, targets).tick().outcomes == ("confirmed",)
    assert Relay(later, targets[0]).status(order, 1) == "confirmed"
    assert Worker(later, targets).tick().outcomes == ()
    assert len(log) == 1


def test_source_cancellation_before_arrival_blocks_receive_after_restart(prepared):
    session, observed = prepared
    src = observed.link.source
    adapter = StoreAdapters(
        session,
        allow=lambda *args: True,
        verify=lambda *args: observed,
        current=lambda *args: observed,
        verify_cancel=lambda *args: src,
    )
    assert adapter.cancellation(b"verified").action == "block"
    with pytest.raises(BusinessRejected, match="CANCELLED"):
        replace(adapter).receive(b"late", "late")
    with pytest.raises(PermissionError):
        replace(adapter, verify_cancel=lambda *args: replace(src, store=OTHER)).cancellation(b"bad")
    with pytest.raises(PermissionError):
        replace(adapter, allow=lambda *args: False).cancellation(b"bad")


@pytest.mark.parametrize("stage,expected", [(0, "owner"), (1, "stop_kitchen"), (2, "waste_refund")])
def test_verified_cancellation_flags_without_modifying_order_or_dispatching(
    prepared, stage, expected
):
    session, observed = prepared
    order = observed.link.order
    src = observed.link.source
    calls = []
    adapter = StoreAdapters(
        session,
        allow=lambda *args: True,
        verify=lambda *args: observed,
        current=lambda *args: observed,
        verify_cancel=lambda *args: src,
        bind=lambda *args: calls.append(args),
    )
    adapter.receive(b"one", "one")
    if stage:
        session.start(order, 1, "start")
    if stage == 2:
        session.kitchen(Action(session.store, order, 2, "insert", revision=1), "insert")
        session.kitchen(Action(session.store, order, 3, "staff", revision=1), "staff")
    before = session.read(order)
    result = adapter.cancellation(b"cancel")
    assert (result.order, result.action) == (order, expected)
    assert replace(adapter).cancellation(b"cancel") == result
    assert session.read(order) == before
    assert adapter.pending_cancellations() == (result,)
    if stage == 2:
        assert adapter.routes(Route)[0].send(signal(session, "order.ready")) == "manual"
        assert not calls
    with pytest.raises(PermissionError):
        replace(adapter, allow=lambda *args: False).pending_cancellations()


def test_same_source_id_with_changed_shop_requires_review(prepared):
    session, observed = prepared
    adapter = StoreAdapters(
        session,
        allow=lambda *args: True,
        verify=lambda *args: observed,
        current=lambda *args: observed,
    )
    adapter.receive(b"one", "one")
    with pytest.raises(BusinessRejected, match="CONFLICT"):
        replace(
            adapter, verify_cancel=lambda *args: replace(observed.link.source, shop=OTHER)
        ).cancellation(b"bad")
    assert adapter.pending_cancellations() == ()


def test_missing_projection_cannot_lose_verified_cancel(prepared, monkeypatch):
    session, observed = prepared
    adapter = StoreAdapters(
        session,
        allow=lambda *args: True,
        verify=lambda *args: observed,
        current=lambda *args: observed,
        verify_cancel=lambda *args: observed.link.source,
    )
    adapter.receive(b"one", "one")
    with monkeypatch.context() as patch:
        patch.setattr(type(session), "_current", lambda *args: None)
        assert adapter.cancellation(b"cancel").action == "review"
    assert adapter.pending_cancellations()[0].action == "owner"
    with pytest.raises(BusinessRejected, match="CANCELLED"):
        adapter.receive(b"late", "late")
