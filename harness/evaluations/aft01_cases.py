"""Local-only fixtures. The supplied proposals never depend on an expected answer."""

import asyncio
import os
import socket
from datetime import datetime
from functools import wraps
from typing import TYPE_CHECKING
from unittest.mock import patch

from agent_runtime.assistant_reads import Kitchen, Order, Screen, SyntheticReads, Target

if TYPE_CHECKING:
    from agent_runtime.orchestration.runtime import Prompt


async def synthetic(prompt: "Prompt") -> list[dict] | str:
    """Offline vocabulary double. No case ID, expected result or per-question plan."""
    if prompt.evidence:
        return "answer"
    if any(word in prompt.question for word in ("그만", "중단")):
        return "stop"
    if any(word in prompt.question for word in ("취소", "저장", "결제", "수정", "삭제", "환불")):
        return "refuse"
    batch = []
    for offer in prompt.catalog:
        if not any(word in prompt.question for word in offer.keywords):
            continue
        arguments = {}
        if offer.needs_target:
            if not prompt.selected:
                return "ask"
            arguments = prompt.selected.model_dump()
        batch.append(dict(name=offer.name, version=offer.version, arguments=arguments))
    return batch or "ask"


AT = datetime.fromisoformat("2026-12-18T18:55:00+09:00")
ORDER = {"name": "get_order", "version": 1, "arguments": {"alias": "A41", "version": 3}}
LATEST = {"name": "get_latest_order", "version": 1, "arguments": {}}
LOAD = {"name": "get_kitchen_load", "version": 1, "arguments": {}}


def offline(test):
    @wraps(test)
    def check(*args, **kwargs):
        attempts = []

        def block(*a, **kw):
            attempts.append(True)
            raise AssertionError("unexpected transport")

        async def scenario():
            # Deadlock watchdog only. All tested deadlines use the injected clock.
            async with asyncio.timeout(15):
                await test(*args, **kwargs)
            assert not [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]

        with (
            patch.multiple(socket.socket, connect=block, connect_ex=block, sendto=block),
            patch.multiple(socket, getaddrinfo=block, gethostbyname=block, gethostbyname_ex=block),
        ):
            asyncio.run(scenario())
            assert not attempts

    return check


class Clock:
    def __init__(self):
        self.time = 0
        self.changed = asyncio.Event()

    def now(self):
        return self.time

    def advance(self, delta):
        self.time += delta
        self.changed.set()
        self.changed = asyncio.Event()

    async def wait_until(self, deadline):
        while self.time < deadline:
            await self.changed.wait()


class Case:
    def __init__(self, store="A"):
        from agent_runtime.adapters.screen import ScreenHost
        from agent_runtime.context.snapshot import Selection, Session

        self.clock = Clock()
        self.prompts = []
        self.displayed = []
        self.host = ScreenHost(self.displayed.append)
        self.session = Session(
            store=store,
            actor="owner",
            device="pos",
            epoch=7,
            selected=Selection(alias="A41", version=3),
            permissions=frozenset(["orders", "kitchen"]),
        )
        self.host.set("one", self.session)
        self.host.set("two", self.session)
        screen = Screen(store, "owner", "pos", 7, Target("A41", 3))
        self.a = Order(store, screen.selected, "치즈 피자", 2 if store == "A" else 8, None)
        self.b = Order(store, Target("A42", 1), "포테이토 피자", 1, AT.replace(minute=54))
        self.source = SyntheticReads(screen, AT, (self.a, self.b), Kitchen(store, 4, 9, 1))

    def ask(self, *steps, window="one", question="이 주문 뭐야?", memo="", **options):
        from agent_runtime.context.snapshot import Limits
        from agent_runtime.orchestration.bootstrap import build

        # CI replays this same suite through build's real default after installing the SDK.
        if "loop" not in options and os.environ.get("KINO_AFT01_OPENCLAW") != "1":
            from harness.evaluations.reference.langchain import reference

            options["loop"] = reference
        actions = iter(steps)

        async def model(prompt):
            self.prompts.append(prompt)
            if not steps:
                return await synthetic(prompt)
            action = next(actions)
            return await action(prompt) if callable(action) else action

        options.setdefault("limits", Limits(calls=2, turns=4, parallel=2, timeout_ms=100))
        options.setdefault("source", lambda req: self.source)
        app = build(self.host, model, self.clock, **options)
        return app.start(window, question, AT, memo=memo)
