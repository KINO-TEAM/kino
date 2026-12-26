"""Procrastinate is only a wake-up mechanism. The same delivery ledger owns both paths."""

from contextlib import asynccontextmanager

import procrastinate


@asynccontextmanager
async def queued(probe, options):
    app = procrastinate.App(
        connector=procrastinate.PsycopgConnector(kwargs=options, min_size=1, max_size=3, timeout=5)
    )

    @app.task(name="relay.reference", retry=False)
    async def consume(name, ref):
        await probe.deliver(name, ref)

    async def enqueue(name, event, due):
        await consume.configure(
            connection=probe.db, queue=probe.trial + "-" + name, schedule_at=due
        ).defer_async(name=name, ref=str(event))

    async def worker(name):
        await app.run_worker_async(
            queues=[probe.trial + "-" + name],
            concurrency=1,
            wait=False,
            listen_notify=False,
            install_signal_handlers=False,
        )

    async def recover():
        from datetime import UTC, datetime

        # Only after our parent observed this worker exit. Do not infer death from age alone.
        stalled = await app.job_manager.get_stalled_jobs(
            queue=probe.trial + "-kitchen", seconds_since_heartbeat=0
        )
        [job] = list(stalled)
        await app.job_manager.retry_job_by_id_async(job.id, datetime.now(UTC))

    probe.recover = recover
    probe.enqueue = enqueue
    probe.worker = worker
    async with app.open_async():
        yield app


async def cross(probe, foreign):
    from datetime import UTC, datetime

    # Inspect the foreign reference with exactly the connection and role used by the worker.
    # Leave the regular allowlist in place after the DB check.
    denied = []
    deliver = probe.deliver

    async def verify(name, ref):
        if ref != str(foreign):
            return await deliver(name, ref)
        query = "SELECT event_id FROM data01.delivery WHERE trial=%s AND event_id=%s"
        args = (probe.trial, foreign)
        assert not await (await probe.db.execute(query, args)).fetchall()
        async with probe.transaction():
            assert not await (await probe.db.execute(query, args)).fetchall()
            changed = await probe.db.execute(
                "UPDATE data01.delivery SET attempts=attempts+1 WHERE trial=%s AND event_id=%s",
                args,
            )
            assert changed.rowcount == 0
        try:
            await deliver(name, ref)
        except PermissionError:
            denied.append(foreign)
        else:
            raise AssertionError("foreign reference reached application")

    probe.deliver = verify
    async with probe.transaction():
        await probe.enqueue("kitchen", foreign, datetime.now(UTC))
    await probe.register()
    await probe.drain("kitchen")
    assert denied == [foreign]
    assert await probe.effects("kitchen") == set(probe.events)
    print("CHECK mixed queue, 24 local effects, 1 foreign delivery blocked by DB")
