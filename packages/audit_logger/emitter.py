"""Async audit event emitter — publishes to an EventBusBackend, flushes to a StorageBackend."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from .backends.base import EventBusBackend, StorageBackend
from .schema import AuditEvent

log = logging.getLogger(__name__)


class AuditEmitter:
    def __init__(
        self,
        event_bus: EventBusBackend,
        storage: StorageBackend,
        kms_backend: Any = None,
        on_alert: Any = None,
    ) -> None:
        self._bus = event_bus
        self._storage = storage
        self._kms = kms_backend
        self._on_alert = on_alert  # async callable(event_dict) -> None

    async def emit(self, event: AuditEvent) -> None:
        data = event.to_dict()
        if self._kms is not None:
            try:
                data["encrypted_payload"] = self._kms.encrypt(
                    json.dumps(event.payload, default=str)
                )
            except Exception:
                pass  # encryption failure must never block governance
        await self._bus.emit(data)
        if data.get("alert") and self._on_alert is not None:
            asyncio.create_task(self._on_alert(data))

    async def flush_to_store(self, batch_size: int = 100) -> int:
        """Read a batch from the event bus, write to storage, then acknowledge."""
        batch = await self._bus.read_batch(batch_size)
        if not batch:
            return 0
        ids = [msg_id for msg_id, _ in batch]
        events = [event for _, event in batch]
        written = await self._storage.write_batch(events)
        if written > 0:
            await self._bus.ack(ids)
        return written
