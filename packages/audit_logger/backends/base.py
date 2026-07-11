"""Abstract base classes for pluggable event bus and storage backends."""
from __future__ import annotations

from abc import ABC, abstractmethod


class EventBusBackend(ABC):
    """Transient event bus — receives emitted events and buffers them for the storage writer."""

    @abstractmethod
    async def emit(self, event: dict) -> None:
        """Publish a single audit event dict."""

    @abstractmethod
    async def read_batch(self, batch_size: int = 100) -> list[tuple[str, dict]]:
        """Return up to batch_size unacknowledged (id, event_dict) tuples."""

    @abstractmethod
    async def ack(self, ids: list[str]) -> None:
        """Acknowledge successfully processed message IDs so they are not re-delivered."""

    async def close(self) -> None:
        """Release any resources held by this backend."""


class StorageBackend(ABC):
    """Persistent audit store — receives flushed event batches from the event bus."""

    @abstractmethod
    async def write_batch(self, events: list[dict]) -> int:
        """Persist a batch of event dicts. Returns the number of events written."""

    async def close(self) -> None:
        """Release any resources held by this backend."""


class NullStorageBackend(StorageBackend):
    """No-op storage backend — used when only event emission is needed (e.g. middleware)."""

    async def write_batch(self, events: list[dict]) -> int:
        return 0
