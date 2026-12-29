"""Offline graph for the approved synthetic cases. No transport or action tools."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context


@dataclass(frozen=True)
class Line:
    key: str
    qty: int


@dataclass(frozen=True)
class Focus:
    surface: Literal["draft", "order"]
    epoch: int
    target: str
    lines: tuple[Line, ...]
    selected: str | None


@dataclass(frozen=True)
class Session:
    store: str
    actor: str
    focus: Focus
    allowed: bool = True


@dataclass(frozen=True)
class Plan:
    step: str
    line: str | None = None
    quantity: int | None = None
    total: int | None = None


class Reads(Protocol):
    """A fixture must scope every read to the session. No generic calls or writes."""

    def quote(self, session: Session, item: str, quantity: int, restore: bool) -> dict: ...
    def status(self, session: Session, operation: str) -> str: ...
    def menu(self, session: Session) -> dict: ...


class State(TypedDict, total=False):
    intent: str
    plan: Plan


# Closed vocabulary keeps free text out of the model, graph, traces and results.
CASES = {
    "한 판 더": "plus_one",
    "이거 한 판 더": "plus_one",
    "두 판 더": "plus_two",
    "두 판으로": "set_two",
    "지난번처럼": "customer",
    "아니, 도우만 원래대로": "restore",
    "7번 주문": "number",
    "품절 변경": "sold_out",
    "결과 확인": "status",
    "메뉴 조회": "menu",
}


def _select(intent: str, focus: Focus, approval: str) -> Plan:
    if intent in ("menu", "status"):
        return Plan(intent)
    if intent == "customer":
        return Plan("ask_customer")
    if intent == "number":
        return Plan("ask_date")
    if intent == "sold_out":
        if approval in ("declined", "expired"):
            return Plan("stop")
        if approval == "version_changed":
            return Plan("reconfirm")
        return Plan("confirm_manually")
    keys = [line.key for line in focus.lines]
    if (
        focus.surface not in ("draft", "order")
        or not focus.target
        or not focus.selected
        or focus.selected not in keys
        or len(set(keys)) != len(keys)
    ):
        return Plan("ask_line")
    line = focus.lines[keys.index(focus.selected)]
    if any(type(row.qty) is not int or not 1 <= row.qty <= 99 for row in focus.lines):
        return Plan("manual")
    qty = {"set_two": 2, "plus_one": line.qty + 1, "plus_two": line.qty + 2, "restore": line.qty}[
        intent
    ]
    if qty > 99:
        return Plan("manual")
    if qty == line.qty and intent != "restore":
        return Plan("unchanged", line.key, qty)
    if focus.surface == "draft":
        return Plan("manual") if intent == "restore" else Plan("draft", line.key, qty)
    return Plan("quote", line.key, qty)


def evaluate(
    text: str,
    session: Session,
    current: Callable[[], Session | None],
    reads: Reads,
    *,
    memo: str = "",
    approval: str = "",
    operation: str | None = None,
    model: Callable[[str], str] = CASES.__getitem__,
) -> Plan:
    """Run one fake turn. Only a previously recorded result can report success."""
    del memo
    if len(text) > 64 or text not in CASES:
        return Plan("manual")

    def valid() -> bool:
        return bool(
            session.store and session.actor and session.allowed is True and current() == session
        )

    def interpret(state: State) -> State:
        if not valid():
            return {"plan": Plan("stale")}
        intent = model(text)
        if intent != CASES[text]:
            return {"plan": Plan("manual")}
        return {"intent": intent, "plan": _select(intent, session.focus, approval)}

    def route(state: State) -> str:
        return "read" if state["plan"].step in {"quote", "status", "menu"} else END

    def read(state: State) -> State:
        if not valid():
            return {"plan": Plan("stale")}
        plan = state["plan"]
        result = Plan("manual")
        if plan.step == "quote" and plan.line and plan.quantity:
            data = reads.quote(session, plan.line, plan.quantity, state["intent"] == "restore")
            total = data.get("total") if isinstance(data, dict) else None
            if type(total) is int and total >= 0:
                result = Plan("quote", plan.line, plan.quantity, total)
        elif plan.step == "menu":
            data = reads.menu(session)
            count = data.get("count") if isinstance(data, dict) else None
            if type(count) is int and count >= 0:
                result = Plan("menu", quantity=count)
        elif plan.step == "status":
            known = operation and reads.status(session, operation) == "done"
            result = Plan("recorded" if known else "reconcile")
        return {"plan": result}

    try:
        with tracing_context(enabled=False):
            graph = StateGraph(State)
            graph.add_node("interpret", interpret)
            graph.add_node("read", read)
            graph.add_edge(START, "interpret")
            graph.add_conditional_edges("interpret", route, ["read", END])
            graph.add_edge("read", END)
            answer = graph.compile().invoke({})
            return answer["plan"] if valid() else Plan("stale")
    except (TimeoutError, ConnectionError, PermissionError):
        return Plan("manual")
