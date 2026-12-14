"""In-process registry of authenticated websocket connections."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import defaultdict

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionHub:
    def __init__(self) -> None:
        self._connections: dict[uuid.UUID, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, customer_id: uuid.UUID, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections[customer_id].add(websocket)

    async def disconnect(self, customer_id: uuid.UUID, websocket: WebSocket) -> None:
        async with self._lock:
            bucket = self._connections.get(customer_id)
            if not bucket:
                return
            bucket.discard(websocket)
            if not bucket:
                self._connections.pop(customer_id, None)

    async def send_to_customer(self, customer_id: uuid.UUID, message: dict) -> int:
        """Send only to that customer's sockets. Never broadcasts globally."""
        async with self._lock:
            sockets = list(self._connections.get(customer_id, ()))
        delivered = 0
        for websocket in sockets:
            try:
                await websocket.send_json(message)
                delivered += 1
            except Exception:  # noqa: BLE001 - dead socket cleanup
                await self.disconnect(customer_id, websocket)
        return delivered

    def count(self, customer_id: uuid.UUID) -> int:
        return len(self._connections.get(customer_id, ()))

    def total(self) -> int:
        return sum(len(v) for v in self._connections.values())


hub = ConnectionHub()
