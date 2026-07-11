"""Configurable audit log retention — prunes events older than TTL."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any


class RetentionManager:
    def __init__(self, retention_days: int = 90) -> None:
        self.retention_days = retention_days

    def cutoff(self) -> datetime:
        return datetime.now(UTC) - timedelta(days=self.retention_days)

    async def prune(self, pg_pool: Any) -> int:
        cutoff = self.cutoff()
        async with pg_pool.acquire() as conn:
            result = await conn.execute(
                "DELETE FROM audit_events WHERE timestamp < $1", cutoff
            )
        return int(result.split()[-1])
