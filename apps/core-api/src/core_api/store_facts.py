"""Optional internal REST transport for one authenticated in-flight question."""

import asyncio
from dataclasses import dataclass
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from restaurant.access.public import AccessError
from restaurant.shared.clock import utc_now
from restaurant.workflows.store_facts import FactScope as FactScope
from restaurant.workflows.store_facts import read_facts

PATH = "/v1/stores/{store_id}/facts/{epoch}"
MAX = 2**53 - 1
Domain = Literal["order", "collection", "kitchen", "inventory", "notice", "reservation"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Intent(Input):
    window: UUID
    sheet: int = Field(strict=True, ge=0, le=MAX)
    include: list[Domain] = Field(min_length=1, max_length=6)

    @field_validator("include")
    @classmethod
    def unique(cls, items):
        if len(set(items)) != len(items):
            raise ValueError("duplicate domain")
        return items


class Question(Intent):
    request_id: UUID


class Selected(Input):
    kind: Literal["selected"]
    order_id: UUID
    expected_revision: int = Field(strict=True, ge=1, le=MAX)


class Latest(Input):
    kind: Literal["latest_accepted"]
    acceptance_ref: UUID


class Lookup(Question):
    target: Selected | Latest = Field(discriminator="kind")


@dataclass(frozen=True)
class Anchor:
    binding: tuple
    ref: UUID | None
    target: tuple[UUID, int]
    expires: float


def mount_facts(app: FastAPI, spec, directory, service):
    if spec.facts_scope is None:
        return
    anchors: dict[UUID, Anchor] = {}
    issued = {}
    reads = set()
    origin = spec.settings.origin

    async def authorize(request, store, epoch, domains):
        if (
            store != spec.rules.store
            or request.url.scheme != "https"
            or request.scope["query_string"]
            or request.headers.getlist("origin") != [origin]
            or request.headers.getlist("host") != [urlsplit(origin).netloc]
        ):
            raise PermissionError
        access = await directory(request)
        if access is None or access.expires_at <= utc_now():
            raise PermissionError
        grant = access.grant
        if (
            type(grant.epoch) is not int
            or not 0 <= epoch == grant.epoch <= MAX
            or type(grant.user) is not UUID
            or type(grant.device) is not UUID
        ):
            raise PermissionError
        scope = spec.facts_scope(grant)
        if type(scope) is not FactScope:
            raise PermissionError
        scope.check(domains)
        return grant, scope

    def release(key):
        issued.pop(key, None)
        anchors.pop(key, None)

    @app.post(PATH + "/questions")
    async def issue(request: Request, store_id: UUID, epoch: int, body: Intent):
        def response(status, **result):
            return JSONResponse(result, status_code=status, headers={"Cache-Control": "no-store"})

        domains = frozenset(body.include)
        try:
            async with asyncio.timeout(spec.settings.timeout_seconds):
                auth = await authorize(request, store_id, epoch, domains)
        except (AccessError, PermissionError):
            return response(403, outcome="denied")
        except Exception:
            return response(503, outcome="unavailable")
        grant, scope = auth
        if len(issued) >= 512 or sum(v[0][0] == grant for v in issued.values()) >= 64:
            return response(429, outcome="unavailable")
        key = uuid4()
        issued[key] = (
            (grant, scope.session, key, body.window, body.sheet, domains),
            monotonic() + 30,
        )
        asyncio.get_running_loop().call_later(60, release, key)
        return response(200, request_id=str(key))

    def finished(task):
        reads.discard(task)
        if not task.cancelled():
            task.exception()

    async def handle(request, store, epoch, body: Question):
        def respond(outcome, status=200, **values):
            return JSONResponse(
                jsonable_encoder(dict(request_id=body.request_id, outcome=outcome, **values)),
                status_code=status,
                headers={"Cache-Control": "no-store"},
            )

        try:
            domains = frozenset(body.include)
            async with asyncio.timeout(spec.settings.timeout_seconds):
                auth = await authorize(request, store, epoch, domains)
                grant, scope = auth
                binding = (grant, scope.session, body.request_id, body.window, body.sheet, domains)
                start = monotonic()
                ticket = issued.get(body.request_id)
                if not ticket or ticket[0] != binding:
                    raise PermissionError
                if start >= ticket[1]:
                    return respond("stale")
                original = anchors.get(body.request_id)
                is_anchor = not isinstance(body, Lookup)
                if is_anchor:
                    target = None
                elif isinstance(body.target, Selected):
                    target = (body.target.order_id, body.target.expected_revision)
                else:
                    if not original or original.ref != body.target.acceptance_ref:
                        raise PermissionError
                    target = original.target
                if original:
                    if (
                        original.binding != binding
                        or (
                            not is_anchor
                            and isinstance(body.target, Selected)
                            and (original.ref is not None or original.target != target)
                        )
                        or (is_anchor and original.ref is None)
                    ):
                        raise PermissionError
                    if start >= original.expires:
                        return respond("stale")
                    target = original.target

                if len(reads) >= 4:
                    return respond("unavailable", 503)
                if not original:
                    # Consume before awaiting. Ambiguous first reads must not resolve a later order.
                    issued[body.request_id] = (binding, start)
                read = asyncio.create_task(
                    asyncio.to_thread(read_facts, service(grant.user), scope, domains, target)
                )
                reads.add(read)
                read.add_done_callback(finished)
                result = await asyncio.shield(read)
                if await authorize(request, store, epoch, domains) != auth:
                    raise PermissionError
                # Preserve the first binding even if two copies finished the DB read together.
                saved = anchors.get(body.request_id)
                if saved is not original:
                    raise PermissionError
                now = monotonic()
                if now >= ticket[1] or body.request_id not in issued:
                    return respond("stale")
                if result["outcome"] not in {"ok", "partial"}:
                    return respond(**result)
                if not saved:
                    if len(anchors) >= 512:
                        return respond("unavailable", 503)
                    saved = Anchor(
                        binding,
                        uuid4() if is_anchor else None,
                        (result["order_id"], result["order_revision"]),
                        ticket[1],
                    )
                    anchors[body.request_id] = saved
                    issued[body.request_id] = ticket
                if is_anchor:
                    return respond("ok", acceptance_ref=saved.ref)
                return respond(**result)
        except (AccessError, PermissionError):
            return respond("denied", 403)
        except Exception:
            return respond("unavailable", 503)

    @app.post(PATH + "/anchor")
    async def anchor(request: Request, store_id: UUID, epoch: int, body: Question):
        return await handle(request, store_id, epoch, body)

    @app.post(PATH)
    async def lookup(request: Request, store_id: UUID, epoch: int, body: Lookup):
        return await handle(request, store_id, epoch, body)
