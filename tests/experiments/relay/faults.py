"""Stop only the disposable replay child. The parent retains the Docker cleanup guard."""

import os
from time import monotonic


def stop(point):
    print("FAULT", point, flush=True)
    os._exit(71)


async def check_count(probe, expected):
    async with probe.transaction():
        cursor = await probe.db.execute(
            "SELECT count(*) FROM data01.delivery WHERE trial=%s AND store_id=%s",
            (probe.trial, probe.store),
        )
        assert await cursor.fetchone() == (expected,)
        if probe.worker:
            cursor = await probe.db.execute(
                "SELECT count(*) FROM procrastinate_jobs WHERE queue_name IN (%s,%s)",
                (probe.trial + "-kitchen", probe.trial + "-ledger"),
            )
            assert await cursor.fetchone() == (expected,)


async def faults(probe, phase):
    all_events = set(probe.events)
    if phase in ("crash-before", "crash-register", "crash-commit"):
        await check_count(probe, 0)
        await probe.register(fault=phase)
        stop(phase)
    await check_count(probe, len(all_events) * 2)
    if phase == "crash-apply":
        # Commit one effect and crash inside the task, before the queue acknowledges it.
        probe.after_apply = lambda: stop(phase)
        await probe.drain("kitchen")
        raise AssertionError("no task executed")

    started = monotonic()
    committed = await probe.effects("kitchen")
    assert len(committed) == 1
    assert not await probe.effects("ledger")
    # An unacknowledged queue job may be delivered again.
    recorded = next(iter(committed))
    await probe.deliver("kitchen", str(recorded))
    assert not probe.finished["kitchen"]
    event = next(iter(all_events - committed))
    old = await probe.claim("kitchen", event)
    assert old and not await probe.claim("kitchen", event)
    if probe.worker:
        await probe.recover()
    await probe.drain("ledger")
    ledger_time = monotonic() - started
    assert await probe.effects("ledger") == all_events
    assert await probe.effects("kitchen") == committed
    async with probe.transaction():
        await probe.db.execute(
            """
            UPDATE data01.delivery SET expires=clock_timestamp()-interval '1 second'
            WHERE (trial,store_id,consumer,event_id)=(%s,%s,%s,%s) AND lease=%s
        """,
            (*probe.key("kitchen", event), old),
        )
    assert not await probe.apply("kitchen", event, old)
    new = await probe.claim("kitchen", event)
    assert new and new != old and not await probe.apply("kitchen", event, old)
    assert await probe.apply("kitchen", event, new)
    assert not await probe.apply("kitchen", event, old)
    await probe.drain("kitchen")
    assert await probe.effects("kitchen") == all_events
    if probe.worker:
        rows = await probe.db.execute(
            "SELECT count(*) FROM procrastinate_jobs "
            "WHERE queue_name IN (%s,%s) AND status!='succeeded'",
            (probe.trial + "-kitchen", probe.trial + "-ledger"),
        )
        assert await rows.fetchone() == (0,)
    await probe.register()
    await check_count(probe, len(all_events) * 2)
    print(
        "CHECK",
        probe.trial,
        "recovered_ms",
        round((monotonic() - started) * 1000, 2),
        "ledger_ms",
        round(ledger_time * 1000, 2),
        "reclaimed",
        1,
        "effects",
        len(all_events) * 2,
    )


async def timer(probe):
    import asyncio

    await probe.register(delay=1)
    await probe.drain("kitchen")
    assert not await probe.effects("kitchen")
    await asyncio.sleep(1.05)
    for name in ("kitchen", "ledger"):
        await probe.drain(name)
        assert await probe.effects(name) == set(probe.events)
    print("CHECK", probe.trial, "scheduled", len(probe.events) * 2)
