"""Offline AI-02 rehearsal. Only the test host can confirm an operation."""

import json
from collections.abc import Callable
from typing import TypedDict
from uuid import UUID

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context


class _Progress(TypedDict):
    operation_id: str
    status: str


def _decode(reply: dict, expected: int) -> str:
    [block] = reply["content"]
    data = json.loads(block["text"])
    status = data["status"]
    if block["type"] != "text" or not isinstance(status, str):
        return "MANUAL"
    if reply["isError"] is True:
        if (
            "structuredContent" not in reply
            and set(data) == {"status"}
            and status
            in {
                "DENIED",
                "EXPIRED",
                "IN_PROGRESS",
                "CONFLICT",
                "NOT_FOUND",
                "FORBIDDEN",
                "UNAUTHENTICATED",
                "INVALID_ARGUMENTS",
            }
        ):
            return status
    elif reply["isError"] is False and reply.get("structuredContent") == data:
        if status == "APPLIED" and set(data) == {"status", "version"}:
            version = data["version"]
            other = reply["structuredContent"]["version"]
            if type(version) is int and type(other) is int and version == expected:
                return status
        if status in {"PENDING", "READY"} and set(data) == {"status"}:
            return status
    return "MANUAL"


class SoldOutRehearsal:
    """One operation per host-bound graph. The resume signal carries no authority."""

    def __init__(self, operation: UUID, call: Callable[[dict], dict], *, preview_version: int):
        if type(preview_version) is not int or preview_version < 1:
            raise ValueError("invalid preview version")
        self._expected = preview_version + 1
        self._id = str(operation)
        self._call = call
        self._config = {"configurable": {"thread_id": self._id}}
        graph = StateGraph(_Progress)
        graph.add_node("wait", self._wait)
        graph.add_node("inspect", self._inspect)
        graph.add_node("apply", self._apply)
        graph.add_edge(START, "wait")
        graph.add_edge("wait", "inspect")
        graph.add_conditional_edges("inspect", self._route, ["wait", "apply", END])
        graph.add_edge("apply", END)
        self._graph = graph.compile(checkpointer=InMemorySaver())

    def _request(self, tool: str) -> str:
        try:
            return _decode(
                self._call({"name": tool, "arguments": {"operation_id": self._id}}), self._expected
            )
        except Exception:
            # A transport fault cannot prove that the change failed.
            return "MANUAL"

    def _read(self) -> str:
        return self._request("sold_out_result_v1")

    def _wait(self, state: _Progress):
        interrupt({"operation_id": state["operation_id"], "status": "PENDING"})
        return {"status": "CHECKING"}

    def _inspect(self, state: _Progress):
        return {"status": self._read() if state["operation_id"] == self._id else "MANUAL"}

    @staticmethod
    def _route(state: _Progress):
        return {"PENDING": "wait", "READY": "apply"}.get(state["status"], END)

    def _apply(self, state: _Progress):
        if state["status"] != "READY" or state["operation_id"] != self._id:
            return {"status": "MANUAL"}
        status = self._request("sold_out_apply_v1")
        if status in {"MANUAL", "READY", "PENDING"}:
            status = self._read()
            if status in {"PENDING", "READY"}:
                status = "MANUAL"
        return {"status": status}

    def start(self) -> str:
        with tracing_context(enabled=False):
            if self._graph.get_state(self._config).values:
                return self._read()
            status = self._read()
            if status != "PENDING":
                return status
            self._graph.invoke({"operation_id": self._id, "status": status}, self._config)
            return status

    def resume(self) -> str:
        with tracing_context(enabled=False):
            snapshot = self._graph.get_state(self._config)
            if not snapshot.interrupts:
                # New process or already finished. Only reconcile, never speculate.
                status = self._read()
                return "MANUAL" if status in {"PENDING", "READY"} else status
            result = self._graph.invoke(Command(resume=True), self._config)
            return result["status"]
