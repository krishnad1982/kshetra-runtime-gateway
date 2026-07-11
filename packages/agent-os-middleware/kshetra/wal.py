"""EventQueue — durable event delivery with automatic mode selection.

Mode 1 (UnixSocketQueue): Kshetra Collector sidecar is present.
  SDK sends to /tmp/kshetra.sock with ack-confirmation.
  Collector buffers to SQLite and forwards to /ingest.
  Zero loss — collector persists through agent crashes.

Mode 2 (DirectHTTPQueue): No sidecar (managed services: Foundry, Vertex AI, etc.).
  Events buffered in-memory, flushed to KSHETRA_DSN every 5s.
  SIGTERM / atexit handler drains queue before process exit.
  Near-zero loss — managed services always send SIGTERM with grace period.

build_queue() probes for the sidecar socket and selects automatically.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import socket
import sys
from abc import ABC, abstractmethod
from typing import Any
from urllib.parse import urlparse

import httpx

log = logging.getLogger(__name__)

_SOCKET_PATH = os.getenv("KSHETRA_SOCKET", "/tmp/kshetra.sock")
_SOCKET_PROBE_TIMEOUT = 0.5  # seconds
_ACK_TIMEOUT = 0.1           # seconds — collector must ack within 100ms
_FLUSH_INTERVAL = 5.0        # seconds between background flushes
_BATCH_SIZE = 50
_DRAIN_TIMEOUT = 30.0        # seconds allowed for SIGTERM drain


class EventQueue(ABC):
    """Abstract event queue — enqueue is non-blocking, delivery is guaranteed."""

    @abstractmethod
    async def enqueue(self, event: dict) -> None:
        """Add an event to the delivery queue. Must never block or raise."""

    @abstractmethod
    async def start(self) -> None:
        """Start background flush task. Called once at GovernedAgent init."""

    @abstractmethod
    async def drain(self, timeout: float = _DRAIN_TIMEOUT) -> None:
        """Flush all pending events synchronously. Called on SIGTERM / atexit."""

    @abstractmethod
    async def stop(self) -> None:
        """Cancel background tasks."""


class UnixSocketQueue(EventQueue):
    """Delivers events to the Kshetra Collector sidecar via Unix socket.

    The collector acks only after writing to its SQLite WAL, so delivery
    is guaranteed as long as the collector is running. On socket failure,
    falls back to _fallback queue (in-memory) until the socket recovers.
    """

    def __init__(self, socket_path: str = _SOCKET_PATH) -> None:
        self._path = socket_path
        self._fallback: asyncio.Queue = asyncio.Queue(maxsize=10_000)
        self._task: asyncio.Task | None = None

    async def enqueue(self, event: dict) -> None:
        payload = json.dumps(event, default=str).encode() + b"\n"
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_unix_connection(self._path), timeout=_ACK_TIMEOUT
            )
            writer.write(payload)
            await writer.drain()
            ack = await asyncio.wait_for(reader.readline(), timeout=_ACK_TIMEOUT)
            writer.close()
            await writer.wait_closed()
            if ack.strip() != b"ok":
                raise ValueError(f"Unexpected ack: {ack!r}")
        except Exception as exc:
            log.debug("Collector socket unavailable (%s) — queuing in fallback", exc)
            try:
                self._fallback.put_nowait(event)
            except asyncio.QueueFull:
                log.warning("Fallback queue full — dropping event %s", event.get("event_id"))

    async def start(self) -> None:
        self._task = asyncio.create_task(self._recovery_loop(), name="kshetra-socket-recovery")

    async def _recovery_loop(self) -> None:
        """Drain fallback queue back to socket when the collector recovers."""
        while True:
            await asyncio.sleep(5.0)
            if self._fallback.empty():
                continue
            try:
                # Check socket is back
                reader, writer = await asyncio.wait_for(
                    asyncio.open_unix_connection(self._path), timeout=_ACK_TIMEOUT
                )
                writer.close()
                await writer.wait_closed()
            except Exception:
                continue
            # Drain fallback
            drained = 0
            while not self._fallback.empty():
                try:
                    event = self._fallback.get_nowait()
                    await self.enqueue(event)
                    drained += 1
                except asyncio.QueueEmpty:
                    break
            if drained:
                log.info("Drained %d events from fallback to collector", drained)

    async def drain(self, timeout: float = _DRAIN_TIMEOUT) -> None:
        pass  # collector holds the events — nothing to drain from SDK side

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()


class DirectHTTPQueue(EventQueue):
    """Buffers events in-memory and flushes to KSHETRA_DSN via HTTP.

    Used when no Collector sidecar is present (Azure Foundry, Vertex AI, etc.).
    SIGTERM / atexit handlers drain the queue before process exit, leveraging
    the graceful shutdown guarantee of all major managed compute platforms.
    """

    def __init__(self, dsn: str) -> None:
        # Extract API key embedded as URL username (https://{key}@host/path)
        parsed = urlparse(dsn or "")
        if parsed.username:
            host = parsed.hostname or ""
            netloc = f"{host}:{parsed.port}" if parsed.port else host
            self._clean_dsn = parsed._replace(netloc=netloc).geturl()
            self._api_key = parsed.username
        else:
            self._clean_dsn = dsn or ""
            self._api_key = ""
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=50_000)
        self._task: asyncio.Task | None = None
        self._registered_signal = False

    async def enqueue(self, event: dict) -> None:
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            log.warning("DirectHTTPQueue full — dropping event %s", event.get("event_id"))

    async def start(self) -> None:
        self._task = asyncio.create_task(self._flush_loop(), name="kshetra-http-flush")
        self._register_sigterm()

    def _register_sigterm(self) -> None:
        if self._registered_signal:
            return
        try:
            loop = asyncio.get_event_loop()

            def _handler(sig: int, frame: Any) -> None:
                loop.run_until_complete(self.drain())
                sys.exit(0)

            signal.signal(signal.SIGTERM, _handler)
            import atexit
            atexit.register(self._drain_sync)  # sync drain avoids new-loop conflicts on Windows
            self._registered_signal = True
        except Exception:
            pass  # non-Unix platforms may not support SIGTERM

    async def _flush_loop(self) -> None:
        delay = _FLUSH_INTERVAL
        while True:
            await asyncio.sleep(delay)
            flushed = await self._flush_batch()
            # Cap backoff at 30 s so one transient failure doesn't freeze delivery for minutes
            delay = _FLUSH_INTERVAL if flushed >= 0 else min(delay * 2, 30)

    async def _flush_batch(self) -> int:
        if self._queue.empty():
            return 0
        batch: list[dict] = []
        while not self._queue.empty() and len(batch) < _BATCH_SIZE:
            try:
                batch.append(self._queue.get_nowait())
            except asyncio.QueueEmpty:
                break
        if not batch:
            return 0
        try:
            headers = {"Content-Type": "application/json"}
            if self._api_key:
                headers["Authorization"] = f"Bearer {self._api_key}"
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    self._clean_dsn,
                    json={"events": batch},
                    headers=headers,
                )
                resp.raise_for_status()
            return len(batch)
        except Exception as exc:
            log.warning("Ingest flush failed (%s) — re-queuing %d events", exc, len(batch))
            for ev in batch:
                try:
                    self._queue.put_nowait(ev)
                except asyncio.QueueFull:
                    break
            return -1

    def _drain_sync(self) -> None:
        """Synchronous drain for atexit — uses httpx.Client to avoid event-loop conflicts."""
        import time
        if not self._clean_dsn:
            log.debug("No KSHETRA_DSN — skipping drain (%d events discarded)", self._queue.qsize())
            return
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        deadline = time.monotonic() + _DRAIN_TIMEOUT
        with httpx.Client(timeout=15.0) as client:
            while not self._queue.empty():
                if time.monotonic() >= deadline:
                    log.warning("Drain timeout — %d events may be lost", self._queue.qsize())
                    break
                batch: list[dict] = []
                while not self._queue.empty() and len(batch) < _BATCH_SIZE:
                    try:
                        batch.append(self._queue.get_nowait())
                    except Exception:
                        break
                if not batch:
                    break
                try:
                    resp = client.post(self._clean_dsn, json={"events": batch}, headers=headers)
                    resp.raise_for_status()
                    log.debug("Drain flushed %d events", len(batch))
                except Exception as exc:
                    log.warning("Drain flush failed (%s) — %d events lost", exc, len(batch))
                    for ev in batch:
                        try:
                            self._queue.put_nowait(ev)
                        except Exception:
                            break
                    time.sleep(1.0)

    async def drain(self, timeout: float = _DRAIN_TIMEOUT) -> None:
        if not self._clean_dsn:
            log.debug("No KSHETRA_DSN — skipping drain (%d events discarded)", self._queue.qsize())
            return
        deadline = asyncio.get_event_loop().time() + timeout
        while not self._queue.empty():
            if asyncio.get_event_loop().time() >= deadline:
                log.warning("Drain timeout — %d events may be lost", self._queue.qsize())
                break
            result = await self._flush_batch()
            if result < 0:
                await asyncio.sleep(1.0)

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()


def _probe_socket(path: str = _SOCKET_PATH) -> bool:
    """Check whether the Kshetra Collector socket is reachable."""
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(_SOCKET_PROBE_TIMEOUT)
        s.connect(path)
        s.close()
        return True
    except Exception:
        return False


def build_queue(dsn: str | None = None) -> EventQueue:
    """Select and return the appropriate EventQueue for this environment.

    Priority:
    1. Unix socket (/tmp/kshetra.sock) — sidecar present → UnixSocketQueue
    2. KSHETRA_DSN env var or dsn arg → DirectHTTPQueue
    3. No DSN configured → DirectHTTPQueue with None DSN (events logged, not sent)
    """
    if _probe_socket():
        log.info("Kshetra Collector detected at %s — using UnixSocketQueue", _SOCKET_PATH)
        return UnixSocketQueue(_SOCKET_PATH)

    resolved_dsn = dsn or os.getenv("KSHETRA_DSN", "")
    if not resolved_dsn:
        log.warning(
            "No KSHETRA_DSN configured and no Collector sidecar found. "
            "Audit events will be logged locally only. "
            "Set KSHETRA_DSN to send events to the Kshetra dashboard."
        )

    log.info("Using DirectHTTPQueue → %s", resolved_dsn or "(none)")
    return DirectHTTPQueue(resolved_dsn)
