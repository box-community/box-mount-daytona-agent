"""Tiny SSE helper: run blocking work in a thread, stream events to the browser."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

SENTINEL = object()


class Emitter:
    """Passed into blocking worker functions so they can push events from a thread."""

    def __init__(self, queue: asyncio.Queue, loop: asyncio.AbstractEventLoop):
        self._queue = queue
        self._loop = loop

    def emit(self, event: str, **data: Any) -> None:
        payload = {"event": event, **data}
        self._loop.call_soon_threadsafe(self._queue.put_nowait, payload)


async def sse_stream(worker: Callable[[Emitter], None]) -> AsyncIterator[str]:
    """Run `worker` in a thread and yield its emitted events as SSE frames."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    emitter = Emitter(queue, loop)

    async def _run() -> None:
        try:
            await asyncio.to_thread(worker, emitter)
        except Exception as exc:  # noqa: BLE001
            emitter.emit("error", message=f"{type(exc).__name__}: {exc}")
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, SENTINEL)

    task = asyncio.create_task(_run())
    try:
        while True:
            item = await queue.get()
            if item is SENTINEL:
                break
            yield f"data: {json.dumps(item)}\n\n"
        yield 'data: {"event": "done"}\n\n'
    finally:
        if not task.done():
            task.cancel()


SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
