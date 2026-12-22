"""Reserve an independent batch before dispatch. Each request owns one executor."""

import asyncio

from ..context.provider import Observation
from ..context.snapshot import Budget, Selection, Stop, isolated
from .registry import Evidence, Proposal, Scope, Tool, ToolRegistry


class ToolExecutor:
    def __init__(self, budget: Budget, registry: ToolRegistry, observation: Observation):
        self.budget = budget
        self.registry = registry
        self.observation = observation
        self.slots = asyncio.Semaphore(budget.limits.parallel)
        self.calls = 0
        self.proposals = 0
        self.pending: dict[str, Proposal] = {}

    def _check(self, p: Proposal) -> Tool:
        self.budget.check()
        tool = self.registry.resolve(self.budget.request, p)
        args = tool.contract.inputs.model_validate(p.arguments)
        if isinstance(args, Selection):
            if self.observation.selected is None:
                raise Stop("clarify")
            if args != self.observation.selected or args != self.budget.request.session.selected:
                raise Stop()
        return tool

    def reserve(self, batch: list) -> dict[str, Proposal]:
        self.budget.check()
        if not batch or self.pending:
            raise Stop()
        before = self.proposals
        self.proposals += len(batch)
        if self.proposals > self.budget.limits.calls:
            raise Stop("call_limit")
        # Only distinct reads of the original snapshot are independent.
        approved = {}
        for index, raw in enumerate(batch, before + 1):
            proposal = Proposal.model_validate(raw)
            self._check(proposal)
            if any(old.name == proposal.name for old in approved.values()):
                raise Stop()
            approved[f"read_{index}"] = proposal
        self.pending.update(approved)
        return approved

    async def execute(self, call_id: str, name: str, args: dict) -> Evidence:
        async with self.slots:
            p = self.pending.pop(call_id, None)
            if p is None or p.name != name:
                raise Stop()
            tool = self._check(p)
            inputs = tool.contract.inputs.model_validate(args)
            if inputs.model_dump() != p.arguments:
                raise Stop()
            req = self.budget.request
            scope = Scope(store=req.session.store, as_of=req.as_of)
            self.budget.check()
            self.calls += 1
            raw = await isolated(tool.handler(scope, inputs))
            self.budget.check()
            return tool.contract.output.model_validate(raw).checked(req, name)
