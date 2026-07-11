"""Postgres storage backend — wraps the existing asyncpg pool."""
from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from .base import StorageBackend

log = logging.getLogger(__name__)

_INSERT_SQL = """
INSERT INTO audit_events
    (event_id, timestamp, agent_id, agent_type, action_type,
     policy_matched, decision, severity, payload_hash, latency_ms,
     metadata, encrypted_payload, alert, department, policy_version)
VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
ON CONFLICT (event_id) DO NOTHING
"""


def _row(e: dict) -> tuple:
    return (
        e["event_id"],
        datetime.fromisoformat(e["timestamp"]),
        e["agent_id"],
        e["agent_type"],
        e["action_type"],
        e.get("policy_matched"),
        e["decision"],
        e["severity"],
        e["payload_hash"],
        e["latency_ms"],
        json.dumps(e.get("metadata", {})),
        e.get("encrypted_payload"),
        e.get("alert", False),
        e.get("department", "default"),
        e.get("policy_version"),
    )


class PostgresBackend(StorageBackend):
    """Writes audit events to Postgres via an asyncpg connection pool."""

    def __init__(self, pool: Any) -> None:
        self._pool = pool

    async def write_batch(self, events: list[dict]) -> int:
        if not events:
            return 0
        async with self._pool.acquire() as conn:
            await conn.executemany(_INSERT_SQL, [_row(e) for e in events])
        return len(events)
