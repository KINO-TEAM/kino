"""One trial per replay of the same committed rows. Workers receive only references."""

from contextlib import asynccontextmanager, nullcontext
from time import monotonic
from uuid import UUID, uuid4

from .faults import stop

CONSUMERS = ("kitchen", "ledger")


class Probe:
    def __init__(self, db, trial, store, events):
        self.db, self.trial, self.store, self.events = db, trial, store, events
        self.finished = {name: {} for name in CONSUMERS}
        self.work = {name: [] for name in CONSUMERS}
        self.enqueue = self.worker = self.after_apply = None
        self.span = lambda name: nullcontext()

    @asynccontextmanager
    async def transaction(self):
        async with self.db.transaction():
            await self.db.execute("SELECT set_config('kino.store_id',%s,true)", (str(self.store),))
            yield

    async def visible(self):
        rows = await self.db.execute("SELECT event_id FROM data01.outbox ORDER BY event_id")
        return [row[0] for row in await rows.fetchall()]

    def key(self, name, event):
        return self.trial, self.store, name, event

    async def register(self, *, fault=None, delay=0):
        async with self.transaction():
            for name in CONSUMERS:
                rows = await self.db.execute(
                    """
                    INSERT INTO data01.delivery(trial,store_id,consumer,event_id,due)
                    SELECT %s,store_id,%s,event_id,clock_timestamp()+%s * interval '1 second'
                    FROM data01.outbox WHERE store_id=%s ORDER BY event_id
                    ON CONFLICT DO NOTHING RETURNING event_id,due
                """,
                    (self.trial, name, delay, self.store),
                )
                for event, due in await rows.fetchall():
                    if fault == "crash-before":
                        stop(fault)
                    if self.enqueue:
                        await self.enqueue(name, event, due)
                    if fault == "crash-register":
                        stop(fault)

    async def claim(self, name, event):
        async with self.transaction():
            lease = uuid4()
            result = await self.db.execute(
                """
                UPDATE data01.delivery SET lease=%s,expires=clock_timestamp()+interval '30 seconds',
                    attempts=attempts+1
                WHERE (trial,store_id,consumer,event_id)=(%s,%s,%s,%s)
                  AND NOT done AND due<=clock_timestamp()
                  AND (expires IS NULL OR expires<=clock_timestamp())
            """,
                (lease, *self.key(name, event)),
            )
            return lease if result.rowcount else None

    async def apply(self, name, event, lease):
        async with self.transaction():
            key = self.key(name, event)
            updated = await self.db.execute(
                """
                UPDATE data01.delivery SET done=true
                WHERE (trial,store_id,consumer,event_id)=(%s,%s,%s,%s)
                  AND NOT done AND lease=%s AND expires>clock_timestamp()
            """,
                (*key, lease),
            )
            if not updated.rowcount:
                return False
            await self.db.execute("INSERT INTO data01.effect VALUES (%s,%s,%s,%s)", key)
        return True

    async def effects(self, name):
        async with self.transaction():
            rows = await self.db.execute(
                """
                SELECT event_id FROM data01.effect JOIN data01.delivery
                  USING (trial,store_id,consumer,event_id)
                WHERE trial=%s AND store_id=%s AND consumer=%s AND done
            """,
                (self.trial, self.store, name),
            )
            return {r[0] for r in await rows.fetchall()}

    async def deliver(self, name, ref):
        started = monotonic()
        event = UUID(ref)
        if name not in CONSUMERS or event not in self.events:
            raise PermissionError("Reference outside the replay")
        with self.span(name):
            lease = await self.claim(name, event)
            if lease and await self.apply(name, event, lease):
                if self.after_apply:
                    self.after_apply()
                assert event not in self.finished[name]
                self.finished[name][event] = monotonic()
                self.work[name].append((monotonic() - started) * 1000)

    async def drain(self, name):
        if self.worker:
            await self.worker(name)
            return
        async with self.transaction():
            rows = await self.db.execute(
                """
                SELECT event_id FROM data01.delivery WHERE trial=%s AND store_id=%s
                  AND consumer=%s AND NOT done AND due<=clock_timestamp()
                ORDER BY event_id
            """,
                (self.trial, self.store, name),
            )
            events = await rows.fetchall()
        for (event,) in events:
            await self.deliver(name, str(event))
