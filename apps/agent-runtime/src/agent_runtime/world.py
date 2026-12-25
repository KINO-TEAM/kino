"""Offline, versioned store evidence rules. No mutation or authorization path."""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .assistant_reads import Rejected, Screen, SyntheticReads, Target, matches, valid_target, verify

VERSION = "world-1"


def clarify_number(text: str, *, business_day_known: bool = False) -> str | None:
    """Only for a standalone display number, never parse requests to modify an order."""
    if not business_day_known and re.fullmatch(r"[1-9][0-9]{0,5}\s*번\s*주문", text.strip()):
        return "어느 영업일의 주문인가요?"
    return None


class Topic(StrEnum):
    ORDER = "accepted"
    KITCHEN = "cooked"
    PAYMENT = "collected"
    PRINT = "printed"
    ORIGINAL = "original_price"
    CATALOG = "current_price"


class Facts(BaseModel):
    """One trusted, synthetic Core projection for a selected line at a single revision."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    store: str
    order: Target
    as_of: AwareDatetime
    accepted: bool | None = None
    cooked: bool | None = None
    collected: bool | None = None
    printed: bool | None = None
    line: Target | None = None
    original_price: int | None = Field(default=None, ge=0)
    current_price: int | None = Field(default=None, ge=0)


@dataclass(frozen=True)
class Finding:
    topic: Topic
    reason: Literal["snapshot", "stale", "not_accepted", "missing_evidence"]
    value: bool | int | None = None
    version: str = VERSION

    @property
    def action(self) -> str:
        return "show" if self.reason == "snapshot" else "stop"


def explain(
    live: Screen,
    source: SyntheticReads,
    facts: Facts,
    topic: Topic,
    *,
    selected_line: Target | None = None,
) -> Finding:
    """Keep independent positive, negative and unknown facts separate."""
    if not isinstance(topic, Topic):
        raise ValueError("unknown topic")
    if (
        not matches(source.screen, live)
        or not valid_target(facts.order)
        or facts.store != live.store
        or facts.order != live.selected
        or facts.as_of != source.as_of
    ):
        return Finding(topic, "stale")
    try:
        reply = source.read(live, source.as_of, "get_order")
        evidence = verify(reply, live, source.as_of, "get_order")
    except Rejected:
        return Finding(topic, "stale")
    if evidence.reason != "answer" or not reply.complete:
        return Finding(topic, "missing_evidence")
    if reply.orders[0].accepted_at is None or facts.accepted is not True:
        return Finding(topic, "not_accepted")
    if topic in (Topic.ORIGINAL, Topic.CATALOG):
        if selected_line is None or facts.line is None:
            return Finding(topic, "missing_evidence")
        if (
            not valid_target(selected_line)
            or not valid_target(facts.line)
            or selected_line != facts.line
        ):
            return Finding(topic, "stale")
    value = getattr(facts, topic.value)
    if value is None:
        return Finding(topic, "missing_evidence")
    return Finding(topic, "snapshot", value)


@dataclass(frozen=True)
class Load:
    reason: Literal["verified", "partial", "unavailable"]
    observed_pizzas: int | None = None
    people: int | None = None
    dispatch_hint: Literal["possible_delay", "unknown"] = "unknown"
    version: str = VERSION

    @property
    def pizzas(self) -> int | None:
        return self.observed_pizzas if self.reason == "verified" else None


def busy(live: Screen, source: SyntheticReads, *, raining: bool | None, people: int | None) -> Load:
    """Partial observations are never totals. Weather is no proof of dispatch state."""
    if people is not None and (type(people) is not int or people < 0):
        raise ValueError("invalid staffing count")
    try:
        reply = source.read(live, source.as_of, "get_kitchen_load")
        verify(reply, live, source.as_of, "get_kitchen_load")
    except Rejected:
        return Load("unavailable")
    if reply.kitchen is None:
        return Load("unavailable")
    return Load(
        "verified" if reply.complete is True else "partial",
        reply.kitchen.pizzas,
        people,
        "possible_delay" if raining is True else "unknown",
    )
