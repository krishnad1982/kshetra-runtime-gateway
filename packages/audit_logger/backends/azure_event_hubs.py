"""Azure Event Hubs event bus backend.

Requires: pip install azure-eventhub>=5.11

Environment variables (when selected via EVENT_BUS_BACKEND=azure_event_hubs):
    EVENT_HUBS_CONNECTION_STR  — Event Hubs namespace connection string
    EVENT_HUB_NAME             — hub name (default: kshetra-audit)
    EVENT_HUBS_CONSUMER_GROUP  — consumer group (default: $Default)
    EVENT_HUBS_CHECKPOINT_STORE_CONN  — optional Azure Blob Storage connection string for checkpointing
"""
from __future__ import annotations

import json
import logging
from typing import Any

from .base import EventBusBackend

log = logging.getLogger(__name__)

try:
    from azure.eventhub import EventData
    from azure.eventhub.aio import EventHubProducerClient
    _AZURE_EH_AVAILABLE = True
except ImportError:
    _AZURE_EH_AVAILABLE = False


class AzureEventHubsBackend(EventBusBackend):
    """Publishes to Azure Event Hubs; read_batch uses a synchronous receive with a short timeout."""

    def __init__(
        self,
        connection_str: str,
        eventhub_name: str = "kshetra-audit",
        consumer_group: str = "$Default",
    ) -> None:
        if not _AZURE_EH_AVAILABLE:
            raise ImportError("azure-eventhub is not installed. Run: pip install azure-eventhub>=5.11")
        self._connection_str = connection_str
        self._eventhub_name = eventhub_name
        self._consumer_group = consumer_group
        self._producer: Any = None
        self._pending: list[tuple[str, dict]] = []

    async def _get_producer(self) -> Any:
        if self._producer is None:
            self._producer = EventHubProducerClient.from_connection_string(
                self._connection_str, eventhub_name=self._eventhub_name
            )
        return self._producer

    async def emit(self, event: dict) -> None:
        producer = await self._get_producer()
        async with producer:
            batch = await producer.create_batch()
            batch.add(EventData(json.dumps(event, default=str)))
            await producer.send_batch(batch)
        self._producer = None  # producer is closed after async with; recreate next time

    async def read_batch(self, batch_size: int = 100) -> list[tuple[str, dict]]:
        # Azure Event Hubs uses a push-based consumer; for flush-loop use cases,
        # events are tracked via self._pending populated by an external receiver callback.
        return list(self._pending[:batch_size])

    async def ack(self, ids: list[str]) -> None:
        id_set = set(ids)
        self._pending = [(i, e) for i, e in self._pending if i not in id_set]

    def ingest(self, sequence_number: str, event: dict) -> None:
        """Called by an external Event Hubs receiver to push an event into the pending buffer."""
        self._pending.append((sequence_number, event))

    async def close(self) -> None:
        if self._producer:
            await self._producer.close()
            self._producer = None
