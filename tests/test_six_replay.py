"""SIM-34 independent manual drills for one synthetic shift, with the fake Host stopped."""

from datetime import datetime, time, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import Role
from restaurant.integrations.public import PracticeInbox, toss
from restaurant.inventory.public import Ingredient, Recipe, Selection, stock
from restaurant.orders.public import Bill, Confirmation, Revision, calculate
from restaurant.shared.idempotency import BusinessRejected
from restaurant.shared.money import Money
from restaurant.workflows.booking_push import Push, dispatch
from restaurant.workflows.order_changes import Sale, progress_kitchen, start_cooking
from restaurant.workflows.pizza_batch import Approval, Price, apply_prices, preview
from restaurant.workflows.recipe_book import freeze, publish
from restaurant.workflows.reservations import Booking, book, release
from restaurant.workflows.stock_events import consume_event
from restaurant.workflows.ticket import Action, Ticket
from restaurant.workflows.toss_collections import Binding, reconcile

from fixtures.atomic import Store
from fixtures.six_replay import CASES, DAY, NOW, OPS, SHIFT, STORE, FakeHost, shift_catalog

ACTOR = UUID(int=5)
OTHER = UUID(SHIFT["other_store_id"])


def test_missing_or_repeated_host_evidence_is_not_silently_reused():
    host = FakeHost()
    rows = list(host.sources.values())
    for invalid in (rows[:-1], [*rows, rows[0]]):
        with pytest.raises(ValueError, match="evidence"):
            FakeHost(invalid)


def test_host_evidence():
    assert NOW.date() == DAY
    assert set(CASES) == {"kitchen", "reservation", "price", "inventory", "toss", "load"}
    host = FakeHost()
    for kind, ref in CASES.items():
        assert host.check(ref).status == "matched", kind
        assert host.check(ref.model_copy(update={"store_id": OTHER})).reason == "wrong_store"
        assert (
            host.check(ref.model_copy(update={"version": ref.version + 1})).reason
            == "stale_version"
        )
    host.stop()
    for ref in CASES.values():
        assert host.check(ref).status == "unknown"


@pytest.fixture
def offline():
    host = FakeHost()
    host.stop()
    return host


def test_manual_order(offline):
    assert offline.check(CASES["kitchen"]).status == "unknown"
    ref = CASES["kitchen"].target
    packet = SHIFT["external"][ref.channel]["packet"]
    saved = []

    def create(store, operation, order):
        assert store == STORE and order.total == 30400
        saved.append(order)
        return UUID(SHIFT["external"][order.channel]["id"])

    inbox = PracticeInbox(SimpleNamespace(create=create))
    assert inbox.receive(OTHER, ref.channel, packet).status == "SCOPE"
    assert inbox.receive(STORE, ref.channel, dict(packet, total=0)).status == "INVALID"
    assert not saved
    for _ in range(2):
        assert inbox.receive(STORE, ref.channel, packet).order_id == ref.order_id
    assert len(saved) == 1 and saved[0].occurred_at.date() == DAY


def test_manual_booking(offline):
    assert offline.check(CASES["reservation"]).status == "unknown"
    ref = CASES["reservation"]
    key = ref.target.reservation_id
    device = (STORE, ACTOR)
    db = Store({device}, NOW, cutoff=time(4), consent={device: 1}, online=set())
    s = db.session(*device)
    updates = [
        row
        for row in OPS["reservations"]
        if UUID(SHIFT["pos"][row["ref"]]["id"]) == ref.target.order_id
    ]
    assert [row["version"] for row in updates] == [1, 2]
    for row in updates:
        at = datetime.fromisoformat(row["alert_at"]) + timedelta(minutes=30)
        scheduled = book(s, Booking(STORE, key, row["version"] - 1, at), row["job"])
    alert = release(s, scheduled, "release")
    assert alert.day == DAY and alert.version == ref.version
    cmd = Push(STORE, key, ref.version, ACTOR, 1)
    with pytest.raises(BusinessRejected, match="OFFLINE"):
        dispatch(s, cmd, "alert")
    db.settings["online"].add(device)
    delivery = dispatch(s, cmd, "alert")
    assert delivery.sent == NOW and delivery.received is None


def test_manual_price(offline):
    assert offline.check(CASES["price"]).status == "unknown"
    ref = CASES["price"]
    menu = ref.target.menu_item_id
    offer = OPS["price_preview"]
    db = Store({(STORE, ACTOR)}, NOW)
    s = db.session(STORE, ACTOR)
    original = Price(
        STORE,
        menu,
        "pizza",
        ref.target.channel,
        ref.target.size_id,
        offer["revision"],
        Money.won(offer["before_krw"]["combo_l"]),
    )
    db.save(STORE, "price", menu, original)
    plan = preview(s, (menu,), Money.won(offer["delta_krw"]))
    with pytest.raises(PermissionError):
        apply_prices(s, plan, "manual")
    assert db.load(STORE, "price", menu) == original
    db.save(STORE, "price-approval", ACTOR, Approval(plan, NOW + timedelta(minutes=1)))
    apply_prices(s, plan, "manual")
    changed = db.load(STORE, "price", menu)
    assert changed.price.amount == offer["after_krw"]["combo_l"]
    assert changed.version == ref.version + 1


def test_manual_inventory(offline):
    assert offline.check(CASES["inventory"]).status == "unknown"
    target = CASES["inventory"].target
    assert target.business_date == DAY and target.recipe_version == SHIFT["recipe_version"]
    hall = SHIFT["pos"]["hall"]
    order = UUID(hall["id"])
    accepted_at = datetime.fromisoformat(hall["accepted_at"])
    snapshot = calculate(
        SimpleNamespace(store_id=STORE, role=Role.OWNER), hall["request"]["items"], shift_catalog()
    )
    (item,) = snapshot.items
    options = tuple(sorted((o.option_id, o.quantity) for o in item.options))
    db = Store(
        {(STORE, ACTOR)},
        accepted_at,
        committed={},
        opening={(STORE, "도우", "g"): 1000},
        origin=accepted_at,
        cooks={(STORE, ACTOR)},
        variants={(STORE, item.menu_item_id, options): ("L", 1)},
    )
    s = db.session(STORE, ACTOR)
    dough = SHIFT["recipes_g"]["combo_l"]["dough"]
    publish(s, Recipe(STORE, "L", 1, (Ingredient("도우", "g", dough),)), "publish")
    accept = stock.Event(STORE, order, UUID(int=30), 1, "accept")
    start = stock.Event(STORE, order, UUID(int=31), 2, "start")
    for event in (accept, start):
        db.settings["committed"][STORE, event.event] = event
    plan = Selection(STORE, order, (("L", 1, item.quantity),))
    sale = Sale(
        Revision(order, hall["order_no"], 1, snapshot),
        Bill(STORE, order, DAY, snapshot.total),
        plan,
    )
    db.save(STORE, "sale", order, sale)
    db.save(STORE, "ticket", order, Ticket(STORE, order, 1, "waiting"))
    freeze(s, plan, "freeze")
    with pytest.raises(BusinessRejected, match="KITCHEN"):
        start_cooking(s, start, "early")
    assert consume_event(s, accept, "accept").state == "reserved"
    assert start_cooking(s, start, "early").state == "reserved"
    baking = progress_kitchen(s, Action(STORE, order, 2, "insert", revision=1), "insert")
    assert baking.actual is None
    assert db.load(STORE, "balance", ("도우", "g")) == stock.Balance(1000, dough, 0)
    db.now += timedelta(seconds=360)
    timer = progress_kitchen(s, Action(STORE, order, baking.version, "timer", revision=1), "timer")
    assert timer.actual is None
    assert db.load(STORE, "balance", ("도우", "g")) == stock.Balance(1000, dough, 0)
    db.now += timedelta(seconds=30)
    done = progress_kitchen(s, Action(STORE, order, timer.version, "staff", revision=1), "staff")
    assert done.actual == 390 and done.state == "done"
    assert db.now <= NOW
    assert db.load(STORE, "balance", ("도우", "g")) == stock.Balance(1000, 0, dough)


def test_manual_toss(offline):
    assert offline.check(CASES["toss"]).status == "unknown"
    ref = CASES["toss"].target
    hall = SHIFT["pos"]["hall"]
    sale = next(row for row in OPS["toss"] if row["transaction"] == ref.transaction_ref)
    assert UUID(hall["id"]) == ref.order_id
    amount = Money.won(hall["total_krw"])
    basket = dict(store_id=STORE, items=hall["request"]["items"], total_krw=amount.amount)
    order = toss.LedgerOrder(
        **basket, id=ref.order_id, channel="pos", source=hall["source"], platform_prepaid=False
    )
    slip = toss.PosSlip(**basket, order_id=order.id, pos_ref="demo")
    payment = toss.PaymentRef(
        store_id=STORE,
        pos_ref="demo",
        transaction_ref=sale["transaction"],
        total_krw=sale["amount"],
    )
    entry = Confirmation(STORE, order.id, UUID(int=44), 1, DAY, "external_card", amount, True)
    bill = Bill(STORE, order.id, DAY, amount, 2, (entry,))

    def compare(bindings):
        return reconcile(
            SimpleNamespace(store_id=STORE, role=Role.OWNER),
            (order,),
            (bill,),
            (toss.Notice(pos=slip, pay=payment),),
            bindings,
        )

    assert compare(()).matched_krw == 0
    assert (
        compare((Binding(STORE, order.id, UUID(int=44), ref.transaction_ref),)).matched_krw
        == amount.amount
    )
