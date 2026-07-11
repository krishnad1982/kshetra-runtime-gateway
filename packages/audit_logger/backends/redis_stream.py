"""Redis Streams event bus backend — the default dev/single-node implementation."""
from __future__ import annotations

import json
import logging
from typing import Any

from .base import EventBusBackend

log = logging.getLogger(__name__)

STREAM_KEY = "kshetra:audit"


class RedisStreamBackend(EventBusBackend):
    """Wraps a redis.asyncio client and uses XADD / XRANGE. XDEL is not used —
    MAXLEN trimming on emit() keeps the stream bounded without racing the WebSocket cursor."""

    def __init__(self, redis_client: Any) -> None:
        self._redis = redis_client

    async def emit(self, event: dict) -> None:
        await self._redis.xadd(
            STREAM_KEY,
            {"data": json.dumps(event, default=str)},
            maxlen=1000,
            approximate=True,
        )

    async def read_batch(self, batch_size: int = 100) -> list[tuple[str, dict]]:
        messages = await self._redis.xrange(STREAM_KEY, count=batch_size)
        return [(msg_id.decode() if isinstance(msg_id, bytes) else msg_id,
                 json.loads(fields[b"data"] if b"data" in fields else fields["data"]))
                for msg_id, fields in messages]

    async def ack(self, ids: list[str]) -> None:
        pass  # MAXLEN trimming on emit() replaces explicit xdel so the WS cursor never races

    async def close(self) -> None:
        try:
            await self._redis.aclose()
        except Exception:
            pass
