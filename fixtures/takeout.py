"""SIM-20 one synthetic chain. No network, storage driver, or physical output."""

from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

from kino_contracts.closing import ClosingRequest
from restaurant.access.public import AuthenticatedUser, Role
from restaurant.inventory.public import Ingredient, Recipe, Selection, stock
from restaurant.operations.public import compare_closing
from restaurant.orders.public import (
    Addition,
    Bill,
    Confirmation,
    Edit,
    Revision,
    calculate,
    collection_ledger,
    quote,
)
from restaurant.shared.idempotency import InputHasher
from restaurant.shared.money import Money
from restaurant.workflows.order_changes import (
    Sale,
    change,
    preview_change,
    progress_kitchen,
    start_cooking,
)
from restaurant.workflows.public import AcceptedOrder, OrderService
from restaurant.workflows.recipe_book import freeze, publish
from restaurant.workflows.slips import Issue, SlipSource, history, issue
from restaurant.workflows.stock_events import consume_event
from restaurant.workflows.ticket import Action, Board
from restaurant.workflows.virtual_device import Action as DeviceAction
from restaurant.workflows.virtual_device import (
    CopyRef,
    DeviceQueue,
    DeviceResult,
    dispatch,
    reconcile,
)

from fixtures.atomic import Store


class Memory:
    """Sequential rehearsal adapter for a single order."""

    def __init__(self, row):
        self.row = row
        self.keys = {}
        self.log = []

    def transaction(self, *args):
        return nullcontext(self)

    def load(self, store, order):
        return self.row

    def prior(self, key):
        return self.keys.get(key)

    def record(self, key, command, result):
        self.keys[key] = (command, result)
        if result:
            self.row = result
            self.log.append(result)


def replay(sample, store):
    if sample["synthetic"] is not True or UUID(sample["store"]) != store:
        raise PermissionError
    order = UUID(sample["order"])
    day = date.fromisoformat(sample["businessDate"])
    now = datetime(2026, 1, 2, 9, tzinfo=UTC)
    actor, old, new, device = (UUID(int=n) for n in range(1, 5))
    ctx = SimpleNamespace(store_id=store, user=AuthenticatedUser(actor), role=Role.OWNER)

    def item(price):
        return dict(
            name="pizza", groups=[], sale_status="on_sale", price=Money.won(price), version=1
        )

    body = {"items": [dict(menu_item_id=str(old), quantity=2)]}
    initial = calculate(ctx, body["items"], {old: item(sample["original"])})
    original = Revision(order, sample["number"], 1, initial)
    hasher = InputHasher(1, {1: bytes(range(32))})
    accepted = AcceptedOrder(
        store,
        actor,
        "orders.order.create",
        "lost",
        1,
        hasher.digest(body),
        original.order,
        now + timedelta(minutes=1),
    )
    # The original response is deliberately not delivered to the caller.
    service = OrderService(SimpleNamespace(open=lambda *_: nullcontext(ctx)), ctx.user, store)
    reader = SimpleNamespace(find=lambda *_: accepted)
    recovered = service.recover_accepted(body, key="lost", hasher=hasher, reader=reader, now=now)
    kitchen = Memory(None)
    kitchen.allowed = lambda *_: True
    kitchen.outcome = "ok"
    kitchen.now = 0
    board = Board(store, actor, kitchen)
    waiting = board.run(Action(store, order, 0, "accept"), key="accept")
    accepted_stock = stock.Event(store, order, UUID(int=11), 1, "accept")
    db = Store(
        {(store, actor)},
        now,
        origin=now,
        outcome="ok",
        committed={(store, accepted_stock.event): accepted_stock},
        opening={(store, "도우", "개"): 2},
        catalog={store: {new: item(sample["replacement"])}},
        edit_approvals={},
        variants={(store, sku, ()): ("pizza", 1) for sku in (old, new)},
        pizza={(store, sku): True for sku in (old, new)},
        collectors={(store, actor)},
        cooks={(store, actor)},
    )
    session = db.session(store, actor)
    plan = Selection(store, order, (("pizza", 1, 2),))
    db.save(store, "sale", order, Sale(original, Bill(store, order, day, initial.total), plan))
    db.save(store, "ticket", order, waiting)
    publish(session, Recipe(store, "pizza", 1, (Ingredient("도우", "개", 1),)), "recipe")
    freeze(session, plan, "freeze")
    consume_event(session, accepted_stock, "accept")
    stock_history = []

    def record_stock(step):
        balance = db.load(store, "balance", ("도우", "개"))
        stock_history.append((step, balance.reserved, balance.consumed))

    record_stock("accept")
    draft = Edit(store, recovered, original.version, (1,), (Addition(new, 1),))
    preview = preview_change(ctx, session, draft)
    command = replace(draft, confirmed=preview.after.total.amount)
    db.settings["edit_approvals"][store, actor, command] = preview
    revision = change(ctx, session, command, key="edit")
    total = quote(revision.snapshot)["total"]["amount"]
    if total != sample["expected"]:
        raise ValueError("unexpected amount")
    started = stock.Event(store, order, UUID(int=12), 2, "start", revision.version)
    db.settings["committed"][store, started.event] = started
    start_cooking(session, started, "start")
    record_stock("start")
    ticket = db.load(store, "ticket", order)
    for name, elapsed, extension in [("insert", 0, 0), ("extend", 300, 120), ("staff", 420, 0)]:
        db.now = now + timedelta(seconds=elapsed)
        action = Action(store, order, ticket.version, name, extension, revision.version)
        ticket = progress_kitchen(session, action, key=name)
        record_stock(name)
    confirm = Confirmation(
        store,
        ticket.order,
        UUID(int=10),
        revision.version,
        day,
        "cash",
        Money.won(total),
        True,
        displayed_total=revision.snapshot.total,
    )
    bill = change(ctx, session, confirm, key="collect")
    bills = Memory(db.load(store, "sale", order).bill)
    balance = db.load(store, "balance", ("도우", "개"))
    slips = Memory(None)
    slips.allowed = lambda _: True
    slips.source = lambda *_: SlipSource(
        store, bill.order, revision.number, revision.version, 2, bill.total
    )
    slips.list_for = lambda *_: slips.log
    slips.evidence = lambda *_: None
    audit = []
    slips.audit = audit.append
    request = Issue(store, bill.order, "customer")
    copy = issue(ctx, slips, request, key="issue")
    states = {}

    def swap(s, prior, state, event):
        assert states.get(s) == prior
        states[s] = state
        audit.append(event)

    queue = DeviceQueue(
        store,
        actor,
        SimpleNamespace(
            load=states.get,
            authorized=lambda *_: True,
            owns_copy=lambda s, c: s == store and c == copy.id,
            compare_and_record=swap,
        ),
    )
    queue.run(DeviceAction("register", device), key="register")
    queue.run(DeviceAction("queue", device, copy.id), key="copy")
    printed = []

    def lost(ref):
        printed.append(ref)
        raise TimeoutError

    printer = SimpleNamespace(
        submit=lost,
        inspect=lambda ref: DeviceResult(ref.copy, "printed" if ref in printed else "unknown"),
    )
    port = queue.bind(device)
    pending = dispatch(port, printer)
    assert pending.status == "unknown" and dispatch(port, printer) is None
    assert issue(ctx, slips, request, key="issue") == copy
    result = reconcile(port, printer, CopyRef(copy.id))
    collected = collection_ledger(ctx, bills, copy.order).daily[day]

    def sheet(source, amount):
        return dict(
            store_id=store,
            business_date=day.isoformat(),
            cutoff="04:00",
            currency="KRW",
            channel="pos",
            source=source,
            basis="order_total",
            discounts="no_discount",
            cancellations="no_cancellation",
            row_unit="order",
            rows=[dict(local_id=revision.number, total=amount)],
        )

    closing = ClosingRequest.model_validate(
        dict(base=sheet("synthetic-pos", total), other=sheet("synthetic-channel", collected))
    )
    compared = compare_closing(closing, store).root
    return dict(
        orders=[recovered, revision.order, ticket.order, bill.order, copy.order],
        number=copy.content.number,
        totals=[total, collected, copy.content.amount.amount, compared.base_total],
        delta=compared.delta,
        actual=ticket.actual,
        stockHistory=stock_history,
        reserved=balance.reserved,
        consumed=balance.consumed,
        collectionVersion=bill.version,
        copies=len(history(ctx, slips, order)),
        printed=len(printed),
        status=result.status,
    )
