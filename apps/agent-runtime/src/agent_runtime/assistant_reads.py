"""AF-02 in-memory snapshots, scoped to one synthetic screen and observation time."""

import re
from dataclasses import dataclass
from datetime import datetime


class Rejected(Exception):
    """A proposal, membership or evidence check failed."""


@dataclass(frozen=True)
class Target:
    alias: str
    version: int


@dataclass(frozen=True)
class Screen:
    store: str
    actor: str
    device: str
    epoch: int
    selected: Target | None
    allowed: bool = True


@dataclass(frozen=True)
class Order:
    store: str
    target: Target
    menu: str
    quantity: int
    accepted_at: datetime | None  # None denotes a draft.
    request: str = ""


@dataclass(frozen=True)
class Kitchen:
    store: str
    orders: int
    pizzas: int
    sides: int


@dataclass(frozen=True)
class Reply:
    screen: Screen
    as_of: datetime
    name: str
    orders: tuple[Order, ...] = ()
    kitchen: Kitchen | None = None
    complete: bool = True


@dataclass(frozen=True)
class SyntheticReads:
    screen: Screen
    as_of: datetime
    orders: tuple[Order, ...]
    kitchen: Kitchen | None
    complete: bool = True

    def read(self, screen: Screen, as_of: datetime, name: str) -> Reply:
        if not matches(self.screen, screen) or self.as_of != as_of:
            raise Rejected
        if name == "get_kitchen_load":
            if self.kitchen is not None and self.kitchen.store != screen.store:
                raise Rejected
            return Reply(screen, as_of, name, kitchen=self.kitchen, complete=self.complete)
        # Reject mixed fixtures rather than silently turning a leak into "no orders".
        if any(row.store != screen.store for row in self.orders):
            raise Rejected
        # This is a point-in-time snapshot, never a revision history.
        if len({r.target.alias for r in self.orders}) != len(self.orders):
            raise Rejected
        if name == "get_order" and screen.selected:
            rows = tuple(r for r in self.orders if r.target == screen.selected)
        elif name == "get_latest_order":
            accepted = []
            for row in self.orders:
                if row.accepted_at is None:
                    continue
                if type(row.accepted_at) is not datetime or row.accepted_at.utcoffset() is None:
                    raise Rejected
                if row.accepted_at <= as_of:
                    accepted.append(row)
            latest = max((r.accepted_at for r in accepted), default=None)
            rows = tuple(r for r in accepted if r.accepted_at == latest)
        else:
            raise Rejected
        return Reply(screen, as_of, name, orders=rows, complete=self.complete)


def valid_target(target: Target) -> bool:
    return (
        type(target) is Target
        and type(target.alias) is str
        and re.fullmatch(r"[A-Z][0-9]{1,5}", target.alias) is not None
        and type(target.version) is int
        and target.version > 0
    )


def matches(bound: Screen, live: Screen | None) -> bool:
    # Validate both copies: Python considers True == 1.
    return (
        all(
            type(s) is Screen
            and s.allowed is True
            and all(type(v) is str and v.strip() for v in (s.store, s.actor, s.device))
            and type(s.epoch) is int
            and s.epoch >= 0
            and (s.selected is None or valid_target(s.selected))
            for s in (bound, live)
        )
        and bound == live
    )


@dataclass(frozen=True)
class Evidence:
    """The only result exposed to the model. No session, memo or raw tool message."""

    tool: str
    reason: str
    summary: str


def _validate_order(row: Order, screen: Screen, as_of: datetime) -> None:
    if (
        type(row) is not Order
        or row.store != screen.store
        or not valid_target(row.target)
        or type(row.menu) is not str
        or type(row.request) is not str
        or row.menu not in ("치즈 피자", "포테이토 피자")
        or row.request not in ("", "커팅 요청", "소스 별도")
        or type(row.quantity) is not int
        or row.quantity <= 0
        or (
            row.accepted_at is not None
            and (
                type(row.accepted_at) is not datetime
                or row.accepted_at.utcoffset() is None
                or row.accepted_at > as_of
            )
        )
    ):
        raise Rejected


def verify(reply: Reply, screen: Screen, at: datetime, name: str) -> Evidence:
    """Fail closed before returning even a partial fact to the model."""
    if (
        type(reply) is not Reply
        or not matches(screen, reply.screen)
        or reply.as_of != at
        or reply.name != name
        or type(reply.complete) is not bool
        or type(reply.orders) is not tuple
    ):
        raise Rejected
    if name == "get_kitchen_load":
        load = reply.kitchen
        if reply.orders:
            raise Rejected
        if load is None:
            return Evidence(name, "unknown", "주방 자료가 없습니다.")
        if (
            type(load) is not Kitchen
            or load.store != screen.store
            or any(type(n) is not int or n < 0 for n in (load.orders, load.pizzas, load.sides))
        ):
            raise Rejected
        if not reply.complete:
            return Evidence(name, "unknown", "수집이 끊겨 전체 주방 대기를 확인할 수 없습니다.")
        return Evidence(
            name,
            "answer",
            f"주방 미완료 {load.orders}건, 피자 {load.pizzas}판, 사이드 {load.sides}개",
        )
    if reply.kitchen is not None:
        raise Rejected
    for row in reply.orders:
        _validate_order(row, screen, at)
    if name == "get_order":
        if not reply.orders and not reply.complete:
            return Evidence(name, "unknown", "수집이 끊겨 선택 주문을 확인할 수 없습니다.")
        if not reply.orders:
            return Evidence(name, "ask", "현재 주문을 다시 선택해 주세요.")
        if len(reply.orders) != 1 or reply.orders[0].target != screen.selected:
            raise Rejected
        source = "선택"
    elif name == "get_latest_order":
        if (
            any(r.accepted_at is None for r in reply.orders)
            or len({r.accepted_at for r in reply.orders}) > 1
            or len({r.target.alias for r in reply.orders}) != len(reply.orders)
        ):
            raise Rejected
        if not reply.complete:
            return Evidence(name, "unknown", "수집이 끊겨 최근 접수를 확인할 수 없습니다.")
        if not reply.orders:
            return Evidence(name, "unknown", "확인된 접수가 없습니다.")
        if len(reply.orders) > 1:
            return Evidence(name, "ask", "동시 접수된 주문 중 어느 주문인가요?")
        source = "최근"
    else:
        raise Rejected
    order = reply.orders[0]
    status = f"{order.accepted_at.isoformat()} 접수 확정" if order.accepted_at else "미저장 초안"
    return Evidence(
        name,
        "answer",
        f"{source} {order.target.alias} 개정 {order.target.version} · {status} · "
        f"{order.menu} {order.quantity}판 {order.request}".rstrip(),
    )
