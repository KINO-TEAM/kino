"""Replay committed references. No network collectors or store actions."""

import asyncio
import os
import sys
from math import ceil
from time import monotonic
from uuid import UUID

import psycopg

from .delivery import CONSUMERS, Probe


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
        autocommit=True,
        options="-c search_path=relay_queue,public -c statement_timeout=5000",
    )
    async with await psycopg.AsyncConnection.connect(**options) as db:
        probe = Probe(
            db,
            mode + "-" + phase,
            UUID(os.environ["RELAY_STORE"]),
            [UUID(e) for e in os.environ["RELAY_EVENTS"].split(",")],
        )
        async with probe.transaction():
            assert set(await probe.visible()) == set(probe.events)
            assert UUID(os.environ["RELAY_FOREIGN"]) not in await probe.visible()
        assert not await probe.visible()
        await measure(probe)


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
