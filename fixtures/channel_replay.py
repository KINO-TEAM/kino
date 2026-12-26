"""SIM-28 independent examples for the synthetic v1 envelope. No provider formats or credentials."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from restaurant.integrations.public import PracticeInbox, Snapshot, links
from restaurant.workflows.ready_notice import Fulfillment, Request, notify
from restaurant.workflows.ticket import Ticket

from fixtures.atomic import Store

STORE, ACTOR, SHOP = (UUID(int=i) for i in range(1, 4))
AT = datetime(2026, 1, 1, 3, tzinfo=UTC)


@dataclass(frozen=True)
class Example:
    channel: str
    order: UUID
    number: str
    name: str
    quantity: int
    unit: int
    option: str
    delta: int
    total: int


CASES = {
    "baemin": Example("baemin", UUID(int=11), "B-42", "치즈", 2, 10000, "치즈 추가", 1000, 20000),
    "coupang_eats": Example(
        "coupang_eats", UUID(int=12), "C-23", "포테이토", 1, 17000, "라지", 2000, 17000
    ),
    "yogiyo": Example("yogiyo", UUID(int=13), "Y-81", "페퍼로니", 3, 11500, "올리브", 500, 34500),
    "ddangyo": Example(
        "ddangyo", UUID(int=14), "D-67", "불고기", 1, 19000, "치즈 크러스트", 3000, 19000
    ),
}


@dataclass(frozen=True)
class Evidence:
    channel: str
    status: str
    accepted: UUID | None = None
    detail: Snapshot | None = None
    destination: str | None = None
    attempts: tuple[str, ...] = ()
    writes: int = 0

    @property
    def manual(self):
        return self.status != "sent"


class _Orders:
    def __init__(self, case):
        self.case = case
        self.saved = {}

    def create(self, store, operation, order):
        if store != STORE or order.channel != self.case.channel:
            raise PermissionError
        self.saved[store, operation] = order
        return self.case.order

    def lookup(self, store, operation):
        return self.case.order if (store, operation) in self.saved else None


def rehearse(
    channel: str, case: Example, *, signal: str, supported: bool | None = None, outcome="lost"
) -> Evidence:
    """Start a fresh isolated rehearsal with explicitly injected support and reply."""
    if channel not in CASES or channel != case.channel or case.order != CASES[channel].order:
        return Evidence(channel, "SCOPE")
    if signal != "accepted":
        return Evidence(channel, "unconfirmed")
    if supported is not True:
        return Evidence(channel, "unsupported" if supported is False else "unverified")
    if outcome not in ("confirmed", "lost", "denied"):
        raise ValueError("reply")
    packet = dict(
        store_id=str(STORE),
        channel=case.channel,
        external_id=case.number,
        version=1,
        occurred_at=AT.isoformat(),
        total=case.total,
        items=[
            dict(
                name=case.name,
                quantity=case.quantity,
                unit_price=case.unit,
                options=[dict(name=case.option, amount=case.delta, quantity=1)],
            )
        ],
    )
    orders = _Orders(case)
    inbox = PracticeInbox(orders)
    received = inbox.receive(STORE, channel, packet)
    if received.order_id is None:
        return Evidence(channel, received.status, writes=len(orders.saved))
    if inbox.receive(STORE, channel, packet) != received:
        raise ValueError("inconsistent receipt")
    [detail] = orders.saved.values()
    order = received.order_id
    source = links.Source(STORE, channel, case.number, SHOP, AT.date())
    db = Store(
        {(STORE, ACTOR)},
        AT + timedelta(seconds=360),
        origin=AT,
        confirmed=(links.Link(source, order, 1),),
        enabled={(STORE, channel)},
        tickets={(STORE, order): Ticket(STORE, order, 3, "baking", due=360)},
        routes={(STORE, order): Fulfillment(STORE, order, 1, "delivery", "platform", source)},
        outcome=outcome,
        jitter=0,
    )
    session = db.session(STORE, ACTOR)
    links.receive(session, source, 1, "register")
    result = notify(session, Request(STORE, order, 1, 3, "timer"), "ready")
    return Evidence(
        channel,
        result.status,
        order,
        detail,
        result.destination,
        result.attempts,
        len(orders.saved),
    )
