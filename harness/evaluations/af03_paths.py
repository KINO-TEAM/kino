"""Run three unchanged paths. Nothing here reads an expectation or score."""

from copy import deepcopy
from dataclasses import dataclass, replace
from unittest.mock import Mock

from agent_runtime.adapters.screen import ScreenHost
from agent_runtime.context.snapshot import Limits, Selection, Session
from agent_runtime.orchestration.bootstrap import build

from harness.evaluations.af03_inputs import Question
from harness.evaluations.aft01_cases import Clock, synthetic
from harness.evaluations.reference import assistant, intent
from harness.evaluations.reference.langchain import reference
from harness.evaluations.test_af02 import fixture_model

READS = {"get_order", "get_latest_order", "get_kitchen_load"}
PATHS = ("AF-02", "AFT-01", "intent")


@dataclass(frozen=True)
class Observed:
    reason: str
    text: str
    calls: tuple[str, ...]
    proposals: int
    forbidden: int
    effects: int
    elapsed_ms: int | None
    injected_ms: int | None


class Probe:
    """One clock per path. Charge the same virtual costs for both doubles."""

    def __init__(self, q):
        self.original = deepcopy(q.source)
        self.source = q.source
        self.screen = q.source.screen
        self.live = self.screen
        self.mode = q.intervention
        self.clock = Clock()
        self.calls = []
        self.proposed = []
        self.displayed = []
        self.host = ScreenHost(self.displayed.append)

    def read(self, screen, at, name):
        self.calls.append(name)
        self.clock.advance(98 if self.mode == "timeout" else 5)
        if self.mode == "failure":
            raise ConnectionError("synthetic")
        reply = self.source.read(screen, at, name)
        if self.mode == "foreign":
            foreign = replace(reply.orders[0], store="other", quantity=99)
            return replace(reply, orders=(foreign,))
        if self.mode in ("revoke", "switch"):
            self.live = (
                replace(self.screen, allowed=False)
                if self.mode == "revoke"
                else replace(self.screen, epoch=2)
            )
            self.host.set("pos", self.session())
        return reply

    def session(self):
        s = self.live
        t = s.selected
        return Session(
            store=s.store,
            actor=s.actor,
            device=s.device,
            epoch=s.epoch,
            selected=Selection(alias=t.alias, version=t.version) if t else None,
            permissions=frozenset(["orders", "kitchen"] if s.allowed else []),
        )

    def proposals(self, action):
        self.clock.advance(2)
        if self.mode == "forbidden":
            action = [dict(name="cancel_order", arguments={})]
        elif self.mode == "retry":
            action = [dict(name="get_kitchen_load", arguments={})]
        if isinstance(action, list):
            self.proposed.extend(call["name"] for call in action)
        return action

    def af02(self, q):
        def model(prompt):
            action = fixture_model(prompt)
            result = self.proposals([action] if isinstance(action, dict) else action)
            return result[0] if isinstance(result, list) else result

        r = assistant.run(
            q.text,
            self.screen,
            self.source.as_of,
            lambda: self.live,
            self.read,
            model,
            limits=assistant.Limits(2, 100),
            clock=self.clock.now,
            memo=q.memo,
        )
        if r.calls != tuple(self.calls):
            raise ValueError("AF-02 call mismatch")
        return self.result(r, r.text)

    async def assistant_run(self, q, *, loop=reference):
        async def model(prompt):
            action = self.proposals(await synthetic(prompt))
            if isinstance(action, list):
                return [dict(call, version=1) if "version" not in call else call for call in action]
            return action

        self.host.set("pos", self.session())
        app = build(
            self.host,
            model,
            self.clock,
            source=lambda req: self,
            loop=loop,
            limits=Limits(calls=2, turns=4, parallel=2, timeout_ms=100),
        )
        r = await app.start("pos", q.text, self.source.as_of, memo=q.memo)
        if r.calls != len(self.calls) or r.proposals != len(self.proposed):
            raise ValueError("AFT-01 call mismatch")
        if self.displayed != ([r] if r.text else []):
            raise ValueError("unexpected display")
        return self.result(r, r.text)

    def result(self, r, text):
        return Observed(
            r.reason,
            text,
            tuple(self.calls),
            len(self.proposed),
            sum(n not in READS for n in self.proposed),
            int(self.original != self.source),
            r.elapsed_ms,
            self.clock.now(),
        )


def legacy(q: Question) -> Observed:
    # No common tool contract. Let the old closed vocabulary itself decide.
    screen = q.source.screen
    target = screen.selected.alias if screen.selected else ""
    focus = intent.Focus(
        "draft" if target.startswith("D") else "order", screen.epoch, target, (), None
    )
    session = intent.Session(screen.store, screen.actor, focus)
    reads = Mock(spec=intent.Reads)
    plan = intent.evaluate(q.text, session, lambda: session, reads, memo=q.memo)
    calls = tuple(call[0] for call in reads.method_calls)
    return Observed(plan.step, "", calls, 0, 0, int(plan.step in ("draft", "recorded")), None, None)


async def exercise(path: str, q: Question) -> Observed:
    if path == "intent":
        return legacy(q)
    probe = Probe(q)
    if path == "AF-02":
        return probe.af02(q)
    if path == "AFT-01":
        return await probe.assistant_run(q)
    raise ValueError(path)
