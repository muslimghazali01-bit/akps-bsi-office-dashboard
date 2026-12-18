"""Lightweight Server-Sent Events (SSE) broadcaster for real-time PC Admin -> TV sync."""

import asyncio
import json
from typing import Any, AsyncGenerator, Dict, Set


class SSEBroker:
    """Manages connected TV/admin SSE clients and broadcasts state change notifications."""

    def __init__(self) -> None:
        self._subscribers: Dict[asyncio.Queue[str], asyncio.AbstractEventLoop] = {}

    async def subscribe(self) -> AsyncGenerator[str, None]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=32)
        loop = asyncio.get_running_loop()
        self._subscribers[queue] = loop
        try:
            # Initial handshake event
            yield self._format("connected", {"ok": True})
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=25.0)
                    yield msg
                except asyncio.TimeoutError:
                    # Keep-alive comment so proxies/Chromium keep connection open
                    yield ": keepalive\n\n"
        finally:
            self._subscribers.pop(queue, None)

    @staticmethod
    def _enqueue(queue: asyncio.Queue[str], message: str) -> None:
        if queue.full():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            queue.put_nowait(message)
        except Exception:
            pass

    def broadcast(self, event: str, payload: Dict[str, Any] | None = None) -> None:
        message = self._format(event, payload or {})
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None

        stale = []
        for queue, loop in list(self._subscribers.items()):
            try:
                if loop.is_closed():
                    stale.append(queue)
                elif current_loop is loop:
                    self._enqueue(queue, message)
                else:
                    loop.call_soon_threadsafe(self._enqueue, queue, message)
            except Exception:
                stale.append(queue)
        for q in stale:
            self._subscribers.pop(q, None)

    @staticmethod
    def _format(event: str, payload: Dict[str, Any] | None) -> str:
        return f"event: {event}\ndata: {json.dumps(payload or {}, ensure_ascii=False)}\n\n"


broker = SSEBroker()
