"""KshetraEventSink — AGT GovernanceEventSinkBase → WAL queue bridge.

Implements the AGT event sink SPI so any AGT component (framework adapters,
GovernanceEventProcessor, MCP gateway) can route governance events into the
Kshetra ingest pipeline without knowing about our WAL queue or backend.

Thread safety: emit() is safe to call from any thread or async context.
  - Called from within the event loop (GovernedAgent.run) → loop.create_task()
  - Called from a background thread (GovernanceEventProcessor) → run_coroutine_threadsafe()
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from agent_os import GovernanceEvent, GovernanceEventSinkBase, SinkExportResult

if TYPE_CHECKING:
    from .wal import EventQueue

log = logging.getLogger(__name__)


class KshetraEventSink(GovernanceEventSinkBase):
    """Bridges AGT GovernanceEvent → Kshetra WAL queue → /api/v1/ingest.

    Usage (GovernedAgent — async context)::

        sink = KshetraEventSink(queue, department="finance")
        sink.emit([event])          # schedules async enqueue via loop.create_task()

    Usage (framework adapters — background thread context)::

        loop = asyncio.get_running_loop()   # capture before starting threads
        sink = KshetraEventSink(queue, department="engineering", loop=loop)
        processor = GovernanceEventProcessor().add_sink(sink)
        # processor calls emit() from its background thread → run_coroutine_threadsafe()
    """

    def __init__(
        self,
        queue: EventQueue,
        *,
        department: str = "default",
        policy_version: str | None = None,
        loop: asyncio.AbstractEventLoop | None = None,
    ) -> None:
        self._queue = queue
        self._department = department
        self._policy_version = policy_version
        self._loop = loop

    def emit(self, events: Sequence[GovernanceEvent]) -> SinkExportResult:
        for evt in events:
            d = self._to_dict(evt)
            self._schedule(self._queue.enqueue(d))
        return SinkExportResult.SUCCESS

    def _schedule(self, coro: object) -> None:
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(coro)  # type: ignore[arg-type]
        except RuntimeError:
            ref = self._loop
            if ref is not None:
                asyncio.run_coroutine_threadsafe(coro, ref)  # type: ignore[arg-type]
            else:
                log.warning("KshetraEventSink: no event loop — event dropped")

    def _to_dict(self, evt: GovernanceEvent) -> dict:
        attrs = evt.attributes or {}
        kind_str = evt.kind.value if hasattr(evt.kind, "value") else str(evt.kind)
        return {
            "event_id": evt.event_id or str(uuid.uuid4()),
            "timestamp": evt.occurred_at or datetime.now(UTC).isoformat(),
            "agent_id": evt.agent_id or attrs.get("agent_id", "unknown"),
            "agent_type": attrs.get("agent_type", "maf"),
            "action_type": kind_str,
            "policy_matched": evt.policy_name or attrs.get("policy_matched", "none"),
            "decision": evt.decision or "allow",
            "severity": evt.severity or "low",
            "payload_hash": str(attrs.get("payload_hash", "")),
            "latency_ms": float(evt.latency_ms or 0),
            "metadata": {
                "reason": evt.reason or "",
                "trace_id": evt.trace_id or "",
                "span_id": evt.span_id or "",
                "agent_did": evt.agent_did or "",
                "resource": evt.resource or "",
                **{
                    k: v
                    for k, v in attrs.items()
                    if k not in ("agent_id", "agent_type", "payload_hash", "policy_matched", "alert")
                },
            },
            "alert": bool(attrs.get("alert", evt.severity in ("critical", "high"))),
            "department": self._department,
            "policy_version": self._policy_version,
        }
