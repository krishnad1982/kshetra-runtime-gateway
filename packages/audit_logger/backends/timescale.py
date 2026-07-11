"""TimescaleDB storage backend — Postgres + hypertable on the timestamp column.

Requires: TimescaleDB extension installed in Postgres.

Environment variables (when selected via STORAGE_BACKEND=timescale):
    POSTGRES_DSN  — same as the Postgres backend

On first write_batch call the backend ensures the hypertable is set up.
"""
from __future__ import annotations

import logging
from typing import Any

from .postgres import PostgresBackend

log = logging.getLogger(__name__)


class TimescaleBackend(PostgresBackend):
    """Extends PostgresBackend with TimescaleDB hypertable creation on startup."""

    def __init__(self, pool: Any) -> None:
        super().__init__(pool)
        self._initialized = False

    async def _ensure_hypertable(self) -> None:
        if self._initialized:
            return
        try:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    "SELECT create_hypertable('audit_events', 'timestamp', "
                    "if_not_exists => TRUE, migrate_data => TRUE)"
                )
                await conn.execute(
                    "SELECT add_retention_policy('audit_events', INTERVAL '90 days', "
                    "if_not_exists => TRUE)"
                )
            log.info("TimescaleDB hypertable ensured for audit_events")
        except Exception:
            log.warning("TimescaleDB hypertable setup failed — continuing with plain Postgres")
        self._initialized = True

    async def write_batch(self, events: list[dict]) -> int:
        await self._ensure_hypertable()
        return await super().write_batch(events)
