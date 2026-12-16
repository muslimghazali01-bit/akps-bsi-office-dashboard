"""Lightweight Server-Sent Events (SSE) broadcaster for real-time PC Admin -> TV sync."""

import asyncio
import json
from typing import Any, AsyncGenerator, Dict, Set


class SSEBroker:
    """Manages connected TV/admin SSE clients and broadcasts state change notifications."""

    def __init__(self) -> None:
        self._subscribers: Set[asyncio.Queue[str]] = set()

    async def subscribe(self) -> AsyncGenerator[str, None]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=32)
        self._subscribers.add(queue)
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
            self._subscribers.discard(queue)

    def broadcast(self, event: str, payload: Dict[str, Any] | None = None) -> None:
        message = self._format(event, payload or {})
        stale = []
        for queue in self._subscribers:
            try:
                if queue.full():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                queue.put_nowait(message)
            except Exception:
                stale.append(queue)
        for q in stale:
            self._subscribers.discard(q)

    @staticmethod
    def _format(event: str, payload: Dict[str, Any]) -> str:
        return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


broker = SSEBroker()
