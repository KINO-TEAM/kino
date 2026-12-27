"""Opt-in, same-origin kitchen transport. No credential issuance or business writes."""

import asyncio
import math
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from restaurant.workflows.subscription import Ticket
from starlette.requests import HTTPConnection

from core_api.kitchen_signals import Feed, Grant, serve_signals

_PATH = "/v1/stores/{store_id}/kitchen/{epoch}"
_MAX_SAFE = 2**53 - 1


@dataclass(frozen=True)
class KitchenAccess:
    """A fresh kitchen-read authorization from the trusted session directory."""

    grant: Grant
    expires_at: datetime


@dataclass(frozen=True)
class ChannelSettings:
    origin: str
    connections: int
    per_store: int
    queue_size: int
    recheck_seconds: float
    timeout_seconds: float

    def __post_init__(self):
        url = urlsplit(self.origin)
        if (
            not url.hostname
            or self.origin != f"https://{url.netloc}"
            or url.username is not None
            or not self.origin.isascii()
            or any(c.isspace() or c in "\\," for c in self.origin)
            or url.port == 0
        ):
            raise ValueError("HTTPS origin required")
        for limit in (self.connections, self.per_store, self.queue_size):
            if type(limit) is not int or limit < 1:
                raise ValueError("invalid capacity")
        for seconds in (self.recheck_seconds, self.timeout_seconds):
            if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
                raise ValueError("invalid deadline")


def mount_kitchen_channel(
    app: FastAPI,
    *,
    enabled: bool = False,
    settings: ChannelSettings | None = None,
    authenticate: Callable[[HTTPConnection], Awaitable[KitchenAccess | None]] | None = None,
    read: Callable[[Grant], Awaitable[Sequence[Ticket]]] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Feed | None:
    """Mount before ASGI startup. Call the returned feed only after commit on this loop."""
    if enabled is not True or settings is None or not callable(authenticate) or not callable(read):
        return None
    feed = Feed(settings.connections)
    active = Counter()
    pending = 0

    async def authorize(conn: HTTPConnection, store_id: UUID, epoch: int) -> KitchenAccess | None:
        ws = conn.scope["type"] == "websocket"
        origins = conn.headers.getlist("origin")
        if (
            conn.scope["scheme"] != ("wss" if ws else "https")
            or conn.scope["query_string"]
            or conn.headers.getlist("host") != [urlsplit(settings.origin).netloc]
            or (
                origins != [settings.origin]
                if ws or origins
                else conn.headers.getlist("sec-fetch-site") != ["same-origin"]
            )
        ):
            return None
        try:
            async with asyncio.timeout(settings.timeout_seconds):
                access = await authenticate(conn)
            if type(access) is not KitchenAccess or type(access.grant) is not Grant:
                return None
            grant = access.grant
            if (
                grant.store == store_id
                and isinstance(grant.device, UUID)
                and isinstance(grant.user, UUID)
                and type(grant.epoch) is int
                and 0 <= grant.epoch == epoch <= _MAX_SAFE
                and access.expires_at > now()
            ):
                return access
        except PermissionError:
            return None
        except Exception:
            if ws:
                raise ConnectionError("directory unavailable") from None
            raise HTTPException(503) from None
        return None

    @app.get(_PATH)
    async def snapshot(
        request: Request, response: Response, store_id: UUID, epoch: int
    ) -> list[Ticket]:
        access = await authorize(request, store_id, epoch)
        if access is None:
            raise HTTPException(403)
        try:
            async with asyncio.timeout(settings.timeout_seconds):
                rows = list(await read(access.grant))
        except PermissionError:
            raise HTTPException(403) from None
        except Exception:
            raise HTTPException(503) from None
        if any(type(row) is not Ticket or row.store != access.grant.store for row in rows):
            raise HTTPException(403)
        refreshed = await authorize(request, store_id, epoch)
        if refreshed is None or refreshed.grant != access.grant:
            raise HTTPException(403)
        response.headers["Cache-Control"] = "no-store"
        return rows

    @app.websocket(_PATH)
    async def subscribe(socket: WebSocket, store_id: UUID, epoch: int):
        nonlocal pending
        # Reserve before the first await, including handshakes and draining connections.
        if pending >= feed.limit:
            await socket.close(code=1013)
            return
        pending += 1
        try:
            try:
                access = await authorize(socket, store_id, epoch)
            except ConnectionError:
                await socket.close(code=1013)
                return
            if access is None:
                await socket.close(code=1008)
                return
            if active[store_id] >= settings.per_store:
                await socket.close(code=1013)
                return

            def next_check():
                remaining = (access.expires_at - now()).total_seconds()
                return max(0, min(settings.recheck_seconds, remaining))

            async def still_allowed():
                nonlocal access
                refreshed = await authorize(socket, store_id, epoch)
                if refreshed is None or refreshed.grant != access.grant:
                    return False
                access = refreshed
                return True

            active[store_id] += 1
            try:
                await serve_signals(
                    socket,
                    feed,
                    access.grant,
                    still_allowed,
                    next_check,
                    settings.queue_size,
                    settings.timeout_seconds,
                )
            finally:
                active[store_id] -= 1
                if not active[store_id]:
                    del active[store_id]
        finally:
            pending -= 1

    return feed
