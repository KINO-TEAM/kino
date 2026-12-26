"""Isolated ASGI rehearsal. Not mounted on the Core app. One process, one event loop."""

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from kino_contracts.wire import ChangeHint, KitchenChangedFrame


@dataclass(frozen=True)
class Grant:
    store: UUID
    user: UUID
    device: UUID
    epoch: int


class Feed:
    """Accept only trusted post-commit observations. Overflow forces a fresh read."""

    def __init__(self, limit: int):
        if type(limit) is not int or limit < 1:
            raise ValueError("capacity")
        self.clients: dict[asyncio.Queue, Grant] = {}
        self.limit = limit

    async def committed(self, store: UUID, order: UUID, version: int, event: UUID, at: datetime):
        if at.utcoffset() is None:
            raise ValueError("offset")
        frame = KitchenChangedFrame(
            schema_version="1.0",
            message_id=str(uuid4()),
            type="kitchen.changed",
            payload=ChangeHint(
                event_id=str(event),
                entity_id=str(order),
                version=version,
                occurred_at=at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            ),
        )
        for queue, grant in tuple(self.clients.items()):
            if grant.store != store:
                continue
            if queue.full():
                del self.clients[queue]
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)
            else:
                queue.put_nowait(frame)


def rehearsal(feed: Feed, origin: str, resolve, read) -> FastAPI:
    """A synchronous synthetic authorization directory and read-only snapshot source."""
    app = FastAPI(openapi_url=None)
    if not origin.startswith("https://"):
        raise ValueError("origin")

    def authorize(connection):
        headers = connection.headers
        values = headers.getlist("authorization")
        if (
            headers.getlist("origin") != [origin]
            or len(values) != 1
            or not values[0].startswith("Bearer ")
            or connection.scope["query_string"]
            or connection.scope["scheme"] not in ("https", "wss")
        ):
            return None
        token = values[0][7:]
        if not token or any(c.isspace() for c in token):
            return None
        try:
            grant = resolve(token)
        except Exception:
            return None
        return grant if type(grant) is Grant else None

    @app.get("/practice/kitchen")
    async def snapshot(request: Request, response: Response):
        grant = authorize(request)
        if grant is None:
            raise HTTPException(403)
        rows = list(read(grant))
        if any(row.store != grant.store for row in rows) or grant != authorize(request):
            raise HTTPException(403)
        response.headers["Cache-Control"] = "no-store"
        return rows

    @app.websocket("/practice/kitchen")
    async def subscribe(socket: WebSocket):
        grant = authorize(socket)
        if grant is None or len(feed.clients) >= feed.limit:
            await socket.close(code=1008)
            return
        queue = asyncio.Queue(maxsize=32)
        feed.clients[queue] = grant
        tasks = set()
        try:
            await socket.accept()
            incoming = asyncio.create_task(socket.receive())
            tasks.add(incoming)
            while True:
                hint = asyncio.create_task(queue.get())
                tasks.add(hint)
                while True:
                    done, _ = await asyncio.wait(
                        tasks, timeout=5, return_when=asyncio.FIRST_COMPLETED
                    )
                    if incoming in done:
                        if incoming.result()["type"] != "websocket.disconnect":
                            await socket.close(code=1008)
                        return
                    if grant != authorize(socket):
                        await socket.close(code=1008)
                        return
                    if queue not in feed.clients:
                        await socket.close(code=1013)
                        return
                    if hint in done:
                        break
                tasks.remove(hint)
                async with asyncio.timeout(5):
                    await socket.send_text(hint.result().model_dump_json())
        except asyncio.CancelledError:
            # ASGI shutdown can race the disconnect frame. Release the slot below.
            return
        except (TimeoutError, OSError):
            with suppress(OSError, RuntimeError):
                await socket.close(code=1013)
        finally:
            feed.clients.pop(queue, None)
            for task in tasks:
                task.cancel()
            with suppress(asyncio.CancelledError):
                await asyncio.gather(*tasks, return_exceptions=True)

    return app
