"""Explicit single-store, single-ASGI-worker installation. No implicit credentials."""

import asyncio
import math
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from restaurant.access.public import AccessError, AuthenticatedUser, StoreAccess
from restaurant.shared.clock import utc_now
from restaurant.shared.idempotency import BusinessRejected, InvalidKey, KeyReused, validate_key
from restaurant.workflows.operating import Operations, ProductionMap
from restaurant.workflows.relay import Relay, Route, Worker
from restaurant.workflows.ticket import Action
from starlette.requests import HTTPConnection

from core_api.kitchen_channel import ChannelSettings, KitchenAccess, mount_kitchen_channel
from core_api.kitchen_signals import Grant
from core_api.store_facts import FactScope, mount_facts


@dataclass(frozen=True)
class StoreRuntime:
    rules: ProductionMap
    worker_user: UUID
    settings: ChannelSettings
    authenticate: Callable[[HTTPConnection], Awaitable[KitchenAccess | None]]
    can_write: Callable[[Grant], bool] | None = None
    routes: Callable[[Operations], tuple[Route, ...]] | None = None
    interval: float = 2
    batch: int = 20
    facts_scope: Callable[[Grant], FactScope | None] | None = None

    def __post_init__(self):
        if (
            not math.isfinite(self.interval)
            or self.interval < 0.1
            or type(self.batch) is not int
            or not 1 <= self.batch <= 100
            or not callable(self.authenticate)
            or not isinstance(self.worker_user, UUID)
        ):
            raise ValueError("invalid store runtime")


class Progress(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    action: Literal["start", "insert", "extend", "staff"]
    version: int = Field(ge=1, le=2**53 - 1)
    seconds: int = Field(default=0, ge=0, le=3600)


def mount_store_runtime(app: FastAPI, spec: StoreRuntime):
    """Call once after create_app, before startup. All grants originate in the server."""
    if getattr(app.state, "runtime_installed", False):
        raise ValueError("runtime already mounted")
    store = spec.rules.store
    app.state.runtime_installed = True

    def service(user, *, clock=utc_now, write=False):
        return Operations(
            StoreAccess(app.state.unit_of_work),
            AuthenticatedUser(user),
            store,
            spec.rules,
            clock=clock,
            kitchen_users=frozenset({user}) if write else frozenset(),
        )

    async def directory(conn):
        access = await spec.authenticate(conn)
        if (
            type(access) is KitchenAccess
            and type(access.grant) is Grant
            and access.grant.store == store
        ):
            return access
        return None

    async def read(grant):
        if grant.store != store:
            raise PermissionError
        try:
            return await asyncio.to_thread(service(grant.user).board)
        except AccessError:
            raise PermissionError from None

    feed = mount_kitchen_channel(
        app, enabled=True, settings=spec.settings, authenticate=directory, read=read
    )
    if feed is None:
        raise ValueError("missing kitchen channel")
    parent = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with parent(application) as state:
            loop = asyncio.get_running_loop()
            stop = asyncio.Event()

            def notify(signal):
                event = feed.committed(
                    signal.store, signal.entity, signal.version, signal.id, utc_now()
                )
                asyncio.run_coroutine_threadsafe(event, loop).result(timeout=3)
                return "confirmed"

            # A replayed hint is harmless. No other destination may assume non-delivery.
            local = Route("kitchen.changed", "local_board", notify, lambda _signal: "retry")
            ops = service(spec.worker_user)
            worker = Worker(ops, (local,), spec.batch)

            def dispatch():
                # Re-read active enrolments off the event loop, separately from the kitchen.
                routes = spec.routes(ops)
                keys = {(r.topic, r.consumer) for r in routes}
                if len(keys) != len(routes) or any(r.topic == "kitchen.changed" for r in routes):
                    raise ValueError("duplicate or reserved route")
                pending = False
                for route in routes:
                    if stop.is_set():
                        break
                    statuses = Relay(ops, route).poll(spec.batch)
                    pending |= any(state != "confirmed" for state in statuses)
                return "attention" if pending else "running"

            def kitchen():
                result = worker.tick()
                return "blocked" if result.blocked else "running"

            application.state.store_worker = worker
            application.state.worker_status = "starting"

            async def run(step, field):
                while not stop.is_set():
                    try:
                        status = await asyncio.to_thread(step)
                    except Exception:
                        # Credentials and source payloads can occur in adapter exception messages.
                        status = "unavailable"
                    setattr(application.state, field, status)
                    try:
                        await asyncio.wait_for(stop.wait(), spec.interval)
                    except TimeoutError:
                        pass

            tasks = [asyncio.create_task(run(kitchen, "worker_status"))]
            application.state.dispatch_status = "disabled"
            if spec.routes is not None:
                application.state.dispatch_status = "starting"
                tasks.append(asyncio.create_task(run(dispatch, "dispatch_status")))
            try:
                yield state
            finally:
                stop.set()
                await asyncio.gather(*tasks)
                application.state.dispatch_status = "stopped"
                application.state.store_worker = None
                application.state.worker_status = "stopped"

    app.router.lifespan_context = lifespan

    mount_facts(app, spec, directory, service)

    if spec.can_write is None:
        return

    @app.post("/v1/stores/{store_id}/kitchen/{epoch}/{order}", status_code=204)
    async def progress(request: Request, store_id: UUID, epoch: int, order: UUID, body: Progress):
        origin = spec.settings.origin
        if (
            store_id != store
            or request.url.scheme != "https"
            or request.scope["query_string"]
            or request.headers.getlist("origin") != [origin]
            or request.headers.getlist("host") != [urlsplit(origin).netloc]
            or not 0 <= epoch <= 2**53 - 1
        ):
            raise HTTPException(403)
        keys = request.headers.getlist("idempotency-key")
        if len(keys) != 1 or (body.action == "extend") != (body.seconds > 0):
            raise HTTPException(422)
        key = keys[0]
        try:
            validate_key(key)
            async with asyncio.timeout(spec.settings.timeout_seconds):
                access = await directory(request)
            if (
                access is None
                or access.grant.epoch != epoch
                or not isinstance(access.grant.device, UUID)
                or not isinstance(access.grant.user, UUID)
                or type(access.grant.epoch) is not int
            ):
                raise PermissionError

            def perform():
                grant = access.grant

                def authorized_clock():
                    now = utc_now()
                    if now >= access.expires_at or spec.can_write(grant) is not True:
                        raise PermissionError
                    return now

                ops = service(grant.user, clock=authorized_clock, write=True)
                if body.action == "start":
                    ops.start(order, body.version, key)
                    return
                current = ops.read(order)
                if current is None:
                    raise BusinessRejected("MISSING")
                ops.kitchen(
                    Action(
                        store,
                        order,
                        body.version,
                        body.action,
                        body.seconds,
                        current.ticket.revision,
                    ),
                    key,
                )

            await asyncio.to_thread(perform)
        except (PermissionError, AccessError):
            raise HTTPException(403) from None
        except (BusinessRejected, KeyReused):
            raise HTTPException(409) from None
        except InvalidKey:
            raise HTTPException(422) from None
        except Exception:
            raise HTTPException(503) from None
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
