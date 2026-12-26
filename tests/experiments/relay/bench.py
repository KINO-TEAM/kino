"""Replay committed references. No network collectors or store actions."""

import asyncio
import os
import sys
from contextlib import AsyncExitStack
from math import ceil
from time import monotonic
from uuid import UUID

import psycopg

from .delivery import CONSUMERS, Probe
from .faults import faults, timer


def percentile(values):
    return round(sorted(values)[ceil(len(values) * 0.95) - 1], 2)


async def measure(probe):
    started = monotonic()
    await probe.register()
    for name in CONSUMERS:
        await probe.drain(name)
    for name in CONSUMERS:
        assert set(probe.finished[name]) == set(probe.events)
        assert await probe.effects(name) == set(probe.events)
        values = [(t - started) * 1000 for t in probe.finished[name].values()]
        print(
            "RESULT",
            probe.trial,
            name,
            "count",
            len(values),
            "batch_p95_ms",
            percentile(values),
            "work_p95_ms",
            percentile(probe.work[name]),
        )
        await probe.deliver(name, str(probe.events[0]))
        assert await probe.effects(name) == set(probe.events)


async def main(mode, phase):
    if not __debug__ or any(k.startswith("PG") for k in os.environ):
        raise RuntimeError("Only the isolated run.py environment is supported")
    options = dict(
        host="127.0.0.1",
        port=int(os.environ["RELAY_PORT"]),
        dbname="kino_test",
        user="kino_app",
        password=os.environ["RELAY_PASSWORD"],
        application_name="relay_probe",
        autocommit=True,
        options="-c search_path=relay_queue,public -c statement_timeout=5000",
    )
    async with await psycopg.AsyncConnection.connect(**options) as db:
        probe = Probe(
            db,
            mode + "-" + ("faults" if phase.startswith("crash-") or phase == "recover" else phase),
            UUID(os.environ["RELAY_STORE"]),
            [UUID(e) for e in os.environ["RELAY_EVENTS"].split(",")],
        )
        async with probe.transaction():
            assert set(await probe.visible()) == set(probe.events)
            assert UUID(os.environ["RELAY_FOREIGN"]) not in await probe.visible()
        assert not await probe.visible()
        foreign = os.environ["RELAY_FOREIGN"]
        try:
            await probe.deliver("ledger", foreign)
        except PermissionError:
            pass
        else:
            raise AssertionError("Foreign reference accepted")
        async with AsyncExitStack() as stack:
            if mode.startswith("queue"):
                from .queueing import queued

                app = await stack.enter_async_context(queued(probe, options))
                if phase == "setup":
                    await app.schema_manager.apply_schema_async()
                    return
            if phase in ("measure", "baseline"):
                if mode.endswith(("-trace", "-outage")):
                    from .traces import traced

                    stack.enter_context(traced(probe, mode.endswith("-outage")))
                await measure(probe)
                row = await db.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE application_name='relay_probe'"
                )
                [count] = await row.fetchone()
                assert 1 <= count <= (4 if probe.worker else 1)
                print("CHECK", probe.trial, "connections_end", count)
            elif phase == "cross":
                from .queueing import cross

                await cross(probe, UUID(foreign))
            elif phase == "timer":
                await timer(probe)
            else:
                await faults(probe, phase)


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
