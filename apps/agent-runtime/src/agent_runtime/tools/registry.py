"""Versioned offline read contracts. Never infer a tool from a question."""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Literal

from pydantic import AwareDatetime, NonNegativeInt, PositiveInt

from ..context.provider import Completeness
from ..context.snapshot import Request, Selection, Stop, Strict


class Empty(Strict):
    pass


class Proposal(Strict):
    name: str
    version: PositiveInt
    arguments: dict[str, object]


class Scope(Strict):
    store: str
    as_of: AwareDatetime


class SyntheticItem(Selection):
    basis: Literal["observed"]
    menu: Literal["치즈 피자", "포테이토 피자"]
    quantity: PositiveInt
    request: Literal["", "커팅 요청", "소스 별도"]
    accepted_at: AwareDatetime | None


class Load(Strict):
    basis: Literal["observed"]
    orders: NonNegativeInt
    pizzas: NonNegativeInt
    sides: NonNegativeInt


class Evidence(Strict):
    status: Literal["ok", "clarify", "unavailable", "denied"]
    source: Literal["get_order", "get_latest_order", "get_kitchen_load"]
    as_of: AwareDatetime
    completeness: Completeness
    warnings: tuple[Literal["partial", "unknown", "select", "tie"], ...]
    data: SyntheticItem | Load | None

    def summary(self) -> str:
        if self.status == "clarify":
            return (
                "동시 접수 중 어느 주문인가요?"
                if "tie" in self.warnings
                else "주문을 선택해 주세요."
            )
        if self.data is None:
            return "조회 자료 미확인"
        d = self.data
        if isinstance(d, Load):
            text = f"주방 미완료 {d.orders}건, 피자 {d.pizzas}판, 사이드 {d.sides}개"
        else:
            label = "선택" if self.source == "get_order" else "최근 확정"
            state = "미저장 초안" if d.accepted_at is None else d.accepted_at.isoformat() + " 접수"
            text = (
                f"{label} {d.alias} 개정 {d.version} · {state} · "
                f"{d.menu} {d.quantity}판 {d.request}"
            )
        return text.rstrip() + (
            " (관측 범위, 전체 미확인)" if self.completeness != "complete" else ""
        )


class Reply(Evidence):
    store: str

    def checked(self, req: Request, name: str) -> Evidence:
        if self.store != req.session.store or self.as_of != req.as_of or self.source != name:
            raise Stop()
        if self.status == "denied" or (self.status == "ok") != (self.data is not None):
            raise Stop()
        if self.status == "clarify":
            expected = {"get_order": ("select",), "get_latest_order": ("tie",)}
            if self.warnings != expected.get(name) or self.completeness != "complete":
                raise Stop()
        elif self.status == "unavailable":
            if self.warnings != ("unknown",):
                raise Stop()
        else:
            if self.completeness == "unknown" or self.warnings != (
                () if self.completeness == "complete" else ("partial",)
            ):
                raise Stop()
            if isinstance(self.data, SyntheticItem):
                item = self.data
                if item.accepted_at is not None and item.accepted_at > req.as_of:
                    raise Stop()
                if name == "get_order":
                    if Selection(alias=item.alias, version=item.version) != req.session.selected:
                        raise Stop()
                elif (
                    name != "get_latest_order"
                    or item.accepted_at is None
                    or self.completeness != "complete"
                ):
                    raise Stop()
            elif name != "get_kitchen_load":
                raise Stop()
        return Evidence.model_validate(self.model_dump(exclude={"store"}))


@dataclass(frozen=True)
class Contract:
    permission: str
    inputs: type[Empty] | type[Selection]
    description: str
    keywords: tuple[str, ...]
    topic: str
    explicit: tuple[str, ...]
    output: type[Reply] = Reply


CONTRACTS = {
    "get_order": Contract(
        "orders",
        Selection,
        "현재 선택된 주문만 조회. 최근 접수로 대체하지 않는다.",
        ("선택", "이 주문", "이거"),
        "선택 주문",
        ("선택 주문", "선택된 주문", "선택한 주문", "이 주문", "이거"),
    ),
    "get_latest_order": Contract(
        "orders",
        Empty,
        "질문 시점 최근 확정 접수만 조회. 초안 제외.",
        ("방금", "최근", "마지막"),
        "최근 확정 주문",
        tuple(
            f"{when} {target}"
            for when in ("방금", "최근", "마지막")
            for target in ("주문", "접수", "받은", "확정", "들어온")
        ),
    ),
    "get_kitchen_load": Contract(
        "kitchen",
        Empty,
        "관측된 주방 대기 건·판·사이드 조회. 누락 추정 금지.",
        ("주방", "몇 판", "밀렸", "대기량"),
        "주방 대기",
        ("주방", "밀렸", "대기량"),
    ),
}


@dataclass(frozen=True)
class Tool:
    name: str
    handler: Callable[[Scope, Selection | Empty], Awaitable[dict]]
    version: int = 1
    kind: Literal["read"] = "read"

    @property
    def contract(self) -> Contract:
        return CONTRACTS[self.name]


class ToolRegistry:
    def __init__(self, tools: Iterable[Tool]):
        self.items = tuple(tools)
        if (
            len(self.items) != len(CONTRACTS)
            or {t.name for t in self.items} != CONTRACTS.keys()
            or any(
                type(t.version) is not int
                or t.version != 1
                or t.kind != "read"
                or not callable(t.handler)
                for t in self.items
            )
        ):
            raise ValueError("expected exactly the three version-1 read tools")

    def allowed(self, req: Request) -> tuple[Tool, ...]:
        return tuple(t for t in self.items if t.contract.permission in req.session.permissions)

    def resolve(self, req: Request, proposal: Proposal) -> Tool:
        for tool in self.allowed(req):
            if proposal.name == tool.name and proposal.version == tool.version:
                return tool
        raise Stop()
