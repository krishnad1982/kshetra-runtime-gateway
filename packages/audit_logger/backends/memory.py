"""Zero-dependency in-process backends — the default when no infrastructure is configured."""
from __future__ import annotations

import logging
import uuid
from collections import deque

from .base import EventBusBackend, StorageBackend

log = logging.getLogger(__name__)


class InMemoryEventBus(EventBusBackend):
    """Simple in-process deque — no Redis, no external services required.

    Events are lost if the process restarts. Suitable for development and
    single-process deployments where durability is not required.
    """

    def __init__(self, maxlen: int = 10_000) -> None:
        self._queue: deque[tuple[str, dict]] = deque(maxlen=maxlen)

    async def emit(self, event: dict) -> None:
        self._queue.append((str(uuid.uuid4()), event))

    async def read_batch(self, batch_size: int = 100) -> list[tuple[str, dict]]:
        batch = []
        while self._queue and len(batch) < batch_size:
            batch.append(self._queue.popleft())
        return batch

    async def ack(self, ids: list[str]) -> None:
        pass  # already consumed from the deque in read_batch


class LoggingStorageBackend(StorageBackend):
    """Writes audit events to the Python logger at DEBUG level.

    No database required — useful as a zero-config default or for local
    development where you just want to see decisions in the console.
    """

    def __init__(self, logger_name: str = "kshetra.audit") -> None:
        self._log = logging.getLogger(logger_name)

    async def write_batch(self, events: list[dict]) -> int:
        for e in events:
            self._log.info(
                "audit decision=%s agent=%s action=%s policy=%s severity=%s latency_ms=%.3f",
                e.get("decision"),
                e.get("agent_id"),
                e.get("action_type"),
                e.get("policy_matched"),
                e.get("severity"),
                e.get("latency_ms", 0),
            )
        return len(events)
