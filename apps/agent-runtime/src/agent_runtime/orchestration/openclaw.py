"""One isolated OpenClaw SDK process per synthetic request, using a private pipe."""

import asyncio
import json
import shutil
from pathlib import Path

from ..context.snapshot import Outcome, Stop
from ..world import clarify_number
from .runtime import GUIDE, Run

WATCHDOG_SECONDS = 15
RUNNER = Path(__file__).resolve().parents[3] / "openclaw"


async def _exchange(run: Run, process: asyncio.subprocess.Process) -> str:
    reader, writer = process.stdout, process.stdin
    assert reader is not None and writer is not None

    async def send(value):
        run.budget.check()
        writer.write(json.dumps(value, allow_nan=False).encode() + b"\n")
        await writer.drain()

    async def receive():
        frame = json.loads(await reader.readline())
        run.budget.check()
        if type(frame) is not dict:
            raise Stop()
        return frame

    await send(
        dict(
            guide=GUIDE,
            question=run.question,
            tools=[
                dict(
                    name=t.name,
                    description=t.contract.description,
                    parameters=t.contract.inputs.model_json_schema(),
                )
                for t in run.tools
            ],
        )
    )
    while True:
        frame = await receive()
        if frame.keys() != {"type", "results"} or frame["type"] != "decide":
            raise Stop()
        returned = {}
        for key, name, text in frame["results"]:
            if key in returned:
                raise Stop()
            returned[key] = (name, text)
        action = await run.decide(returned)
        await send(action)
        if isinstance(action, str):
            if await receive() != {"type": "finish", "action": action}:
                raise Stop()
            writer.close()
            if await process.wait() != 0:
                raise Stop("unavailable")
            return action
        pending = {item["id"]: item for item in action}
        calls = []
        for _ in action:
            call = await receive()
            if call.keys() != {"type", "name", "args", "id"} or call["type"] != "read":
                raise Stop()
            if type(call["id"]) is not str:
                raise Stop()
            item = pending.pop(call["id"], None)
            # bool/int and float/int compare equal in Python but are not identical wire types.
            if (
                item is None
                or item["name"] != call["name"]
                or json.dumps(call["args"], sort_keys=True)
                != json.dumps(item["args"], sort_keys=True)
            ):
                raise Stop()
            calls.append(item)
        # The SDK starts the batch together. Preserve request order on the pipe,
        # even if the host's limited reads complete in the opposite order.
        jobs = [
            asyncio.create_task(run.dispatch(call["id"], call["name"], call["args"]))
            for call in calls
        ]
        try:
            values = await asyncio.gather(*jobs)
        finally:
            for job in jobs:
                if not job.done():
                    job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
        for call, value in zip(calls, values, strict=True):
            await send(dict(id=call["id"], value=value))


async def openclaw(run: Run) -> Outcome:
    node = shutil.which("node")
    if not node:
        raise Stop("unavailable")
    # The host's injected clock still owns the stricter request deadline. The wall
    # watchdog also terminates a hung SDK when using a frozen simulation clock.
    async with asyncio.timeout(WATCHDOG_SECONDS):
        process = await asyncio.create_subprocess_exec(
            node,
            "--permission",
            f"--allow-fs-read={RUNNER}",
            str(RUNNER / "worker.mjs"),
            cwd=RUNNER,
            env={},
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=65536,
        )
        try:
            action = await _exchange(run, process)
            return run.render(action, clarification=clarify_number(run.question))
        finally:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            # The exit code may arrive before the pipe transports have closed.
            # The host alarm can cancel this task while an earlier budget check
            # is already unwinding. Finish reaping the worker before propagating it.
            cleanup = asyncio.create_task(process.communicate())
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                await cleanup
                raise
