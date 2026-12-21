"""Event channel to the UI (WebSocket /ws/events).

publish() may be called from any thread (sessions run in their own threads,
settings listeners in the request thread) - the message is handed to the
server's event loop and distributed there to all connected clients. A slow
client blocks neither the sender nor the others.
"""

import asyncio
import json
from typing import Any

from fastapi import WebSocket


class EventHub:
    def __init__(self):
        self._clients: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    @property
    def client_count(self) -> int:
        return len(self._clients)

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    def publish(self, event: dict[str, Any]) -> None:
        """Thread-safe; a no-op without a running server (e.g. CLI/tests)."""
        loop = self._loop
        if loop is None or loop.is_closed() or not self._clients:
            return
        text = json.dumps(event)
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            loop.create_task(self._broadcast(text))
        else:
            asyncio.run_coroutine_threadsafe(self._broadcast(text), loop)

    async def _broadcast(self, text: str) -> None:
        for ws in list(self._clients):
            try:
                await ws.send_text(text)
            except Exception:  # connection gone - do not try again next time
                self._clients.discard(ws)
