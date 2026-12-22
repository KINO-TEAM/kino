"""Freeze AF-02's in-memory source at submission. No thread, DB or remote I/O."""

from ..assistant_reads import Rejected, Screen, SyntheticReads, Target, matches, verify
from ..context.snapshot import Request, Stop
from ..tools.registry import CONTRACTS, Empty, Scope, Selection, Tool, ToolRegistry


def read_registry(req: Request, source: SyntheticReads) -> ToolRegistry:
    s = req.session
    target = Target(s.selected.alias, s.selected.version) if s.selected else None
    screen = Screen(s.store, s.actor, s.device, s.epoch, target)

    def bind(name: str) -> Tool:
        async def handle(scope: Scope, args: Selection | Empty) -> dict:
            if (
                not matches(screen, source.screen)
                or scope.store != s.store
                or scope.as_of != req.as_of
            ):
                raise Stop()
            try:
                reply = source.read(screen, req.as_of, name)
                fact = verify(reply, screen, req.as_of, name)
            except Rejected as exc:
                raise Stop() from exc
            result = dict(
                store=scope.store,
                source=name,
                as_of=scope.as_of,
                completeness="complete" if reply.complete else "partial",
                status="ok",
                warnings=() if reply.complete else ("partial",),
                data=None,
            )
            if reply.kitchen is not None:
                k = reply.kitchen
                result["data"] = dict(
                    basis="observed", orders=k.orders, pizzas=k.pizzas, sides=k.sides
                )
            elif fact.reason == "answer":
                row = reply.orders[0]
                result["data"] = dict(
                    basis="observed",
                    alias=row.target.alias,
                    version=row.target.version,
                    menu=row.menu,
                    quantity=row.quantity,
                    request=row.request,
                    accepted_at=row.accepted_at,
                )
            elif fact.reason == "ask":
                result.update(
                    status="clarify", warnings=("select" if name == "get_order" else "tie",)
                )
            else:
                result.update(status="unavailable", warnings=("unknown",), completeness="unknown")
            return result

        return Tool(name, handle)

    return ToolRegistry(bind(name) for name in CONTRACTS)
