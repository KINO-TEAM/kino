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
