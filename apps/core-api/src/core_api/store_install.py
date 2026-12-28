"""Activate a single-store process after schema and permission checks."""

import asyncio
import json
import re
from contextlib import asynccontextmanager
from datetime import date
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Response
from restaurant.access.public import AccessError, AuthenticatedUser, StoreAccess
from restaurant.shared.idempotency import ResultUnavailable
from restaurant.workflows.device_sessions import Directory, prepare_store
from restaurant.workflows.operating import Operations
from restaurant.workflows.operation_closing import ClosingDesk
from restaurant.workflows.shift_summary import shift_summary
from restaurant.workflows.store_facts import FactScope

from core_api.dependencies import CurrentUserDep
from core_api.kitchen_channel import ChannelSettings, KitchenAccess
from core_api.rest.pos_operations import Desk, create_pos_router
from core_api.store_profile import StoreProfile
from core_api.store_runtime import StoreRuntime, mount_store_runtime

COOKIE = "__Host-kino-device"
PREFIX = "/v1/stores/{store_id}/devices"


def _deny():
    return HTTPException(403, headers={"Cache-Control": "no-store"})


async def _body(request, fields):
    # Keep the code/PIN out of FastAPI's validation echo and accept no URL transport.
    try:
        if request.headers.getlist("content-type") != ["application/json"]:
            raise ValueError
        data = bytearray()
        async for part in request.stream():
            if len(data) + len(part) > 512:
                raise ValueError
            data.extend(part)

        def unique(pairs):
            if len(dict(pairs)) != len(pairs):
                raise ValueError
            return dict(pairs)

        row = json.loads(data, object_pairs_hook=unique)
        if (
            type(row) is dict
            and set(row) == set(fields)
            and all(type(x) is str for x in row.values())
        ):
            return row
    except (ValueError, RecursionError):
        pass
    raise _deny()


def install_store(
    app: FastAPI,
    profile: StoreProfile,
    *,
    routes=None,
    can_read_slips=None,
    reminders=None,
    bridge_read=None,
):
    directory = Directory(profile)
    store = profile.store
    rules = profile.mapping()
    origin = profile.origin
    settings = ChannelSettings(origin, 32, 32, 32, 5, 4)

    def ops(user):
        return Operations(
            StoreAccess(app.state.unit_of_work), AuthenticatedUser(user), store, rules
        )

    def start():
        worker = ops(profile.worker)
        prepare_store(worker, app.state.unit_of_work, (f.recipe(store) for f in profile.recipes))
        directory.restore(worker)

    parent = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with parent(application) as state:
            await asyncio.to_thread(start)
            yield state

    app.router.lifespan_context = lifespan

    def session(conn):
        values = [
            part.strip().partition("=")[2]
            for header in conn.headers.getlist("cookie")
            for part in header.split(";")
            if part.strip().partition("=")[0] == COOKIE
        ]
        if len(values) != 1 or not re.fullmatch("[0-9a-f]{64}", values[0]):
            raise PermissionError
        lease = directory.read(values[0])
        if not lease:
            raise PermissionError
        directory.validate(ops(lease.grant.user), lease)
        return lease

    async def authenticate(conn):
        try:
            lease = await asyncio.to_thread(session, conn)
        except (PermissionError, AccessError):
            return None
        return KitchenAccess(lease.grant, lease.expires)

    def writable(grant):
        lease = directory.find(grant)
        return lease is not None and lease.use in {"pos", "kitchen"}

    def facts(grant):
        lease = directory.find(grant)
        if lease and lease.use == "pos":
            return FactScope(
                lease.session, frozenset({"order", "kitchen", "notice", "reservation", "inventory"})
            )
        return None

    mount_store_runtime(
        app,
        StoreRuntime(
            rules,
            profile.worker,
            settings,
            authenticate,
            can_write=writable,
            routes=routes,
            interval=profile.interval,
            facts_scope=facts,
        ),
    )

    def boundary(request, store_id):
        headers = request.headers
        origins = headers.getlist("origin")
        if (
            store_id != store
            or request.url.scheme != "https"
            or request.scope["query_string"]
            or headers.getlist("host") != [urlsplit(origin).netloc]
            or not (
                origins == [origin]
                or (
                    not origins
                    and request.method == "GET"
                    and headers.getlist("sec-fetch-site") == ["same-origin"]
                )
            )
        ):
            raise _deny()

    def pos(request, user):
        boundary(request, store)
        try:
            lease = session(request)
        except (AccessError, PermissionError):
            raise _deny() from None
        if not lease or lease.use != "pos" or lease.grant.user != user:
            raise _deny()
        return lease

    app.include_router(
        create_pos_router(
            Desk(
                rules,
                lambda req, user: pos(req, user).session,
                directory.active,
                can_read_slips=can_read_slips,
                reminders=reminders,
                bridge_read=bridge_read,
            )
        )
    )

    @app.post(PREFIX + "/session")
    async def pair(store_id: UUID, request: Request, response: Response, user: CurrentUserDep):
        boundary(request, store_id)
        row = await _body(request, ("device", "code"))
        if not re.fullmatch("[0-9a-f]{64}", row["code"]):
            raise _deny()
        try:
            raw, lease = await asyncio.to_thread(
                directory.issue, ops(user.id), UUID(row["device"]), row["code"]
            )
        except (ValueError, PermissionError, AccessError):
            raise _deny() from None
        response.set_cookie(
            COOKIE, raw, secure=True, httponly=True, samesite="strict", max_age=profile.lifetime
        )
        response.headers["Cache-Control"] = "no-store"
        return lease.public()

    @app.get("/v1/store/session")
    def current(request: Request, response: Response):
        boundary(request, store)
        response.headers["Cache-Control"] = "no-store"
        try:
            return session(request).public()
        except (PermissionError, AccessError):
            raise _deny() from None

    @app.delete(PREFIX + "/session", status_code=204)
    def logout(store_id: UUID, request: Request):
        boundary(request, store_id)
        try:
            lease = session(request)
            directory.revoke(ops(lease.grant.user), lease, lease.grant.device)
        except (PermissionError, AccessError):
            raise _deny() from None
        response = Response(status_code=204, headers={"Cache-Control": "no-store"})
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return response

    async def verified(request, store_id, user, day=None):
        boundary(request, store_id)
        lease = await asyncio.to_thread(pos, request, user.id)
        pin = (await _body(request, ("pin",)))["pin"]
        if not re.fullmatch("[0-9]{6,12}", pin):
            raise _deny()
        service = ops(user.id)
        try:
            proof = await asyncio.to_thread(directory.verify, service, lease, pin, day)
        except (AccessError, PermissionError):
            raise _deny() from None
        return service, lease, proof

    @app.post(PREFIX + "/{device}/revoke", status_code=204)
    async def revoke(store_id: UUID, device: UUID, request: Request, user: CurrentUserDep):
        service, lease, _ = await verified(request, store_id, user)
        try:
            await asyncio.to_thread(directory.revoke, service, lease, device)
        except (AccessError, PermissionError):
            raise _deny() from None
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @app.post(PREFIX + "/closing/{day}")
    async def closing(
        store_id: UUID, day: date, request: Request, response: Response, user: CurrentUserDep
    ):
        service, lease, proof = await verified(request, store_id, user, day)

        def active(ctx, target):
            return directory.find(lease.grant) == lease

        desk = ClosingDesk(service, lease.session, active, lambda target: proof)
        response.headers["Cache-Control"] = "no-store"
        try:
            result = await asyncio.to_thread(desk.read, store, day)
        except ResultUnavailable:
            raise HTTPException(409, headers={"Cache-Control": "no-store"}) from None
        except (AccessError, PermissionError):
            raise _deny() from None
        return dict(day=day, total=result.total.amount)

    @app.get(PREFIX + "/stock")
    def stock(store_id: UUID, request: Request, response: Response):
        boundary(request, store_id)
        response.headers["Cache-Control"] = "no-store"
        try:
            lease = session(request)
            return directory.stock(ops(lease.grant.user), lease)
        except (AccessError, PermissionError):
            raise _deny() from None

    @app.get(PREFIX + "/shift")
    def shift(store_id: UUID, request: Request, response: Response):
        boundary(request, store_id)
        response.headers["Cache-Control"] = "no-store"
        try:
            lease = session(request)
            return shift_summary(ops(lease.grant.user), directory, lease)
        except (AccessError, PermissionError):
            raise _deny() from None
