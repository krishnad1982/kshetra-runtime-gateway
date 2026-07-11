"""Webhook alert dispatcher — fire-and-forget HTTP POST to registered URLs."""
from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)


class WebhookDispatcher:
    """Caches registered webhooks and dispatches alert events to matching URLs."""

    def __init__(self) -> None:
        self._webhooks: list[dict] = []

    async def load_from_db(self, pool: Any) -> None:
        """Load active webhook registrations from Postgres into memory."""
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT webhook_id, url, events FROM webhooks WHERE active = TRUE"
            )
        self._webhooks = [dict(r) for r in rows]
        log.debug("Loaded %d active webhooks", len(self._webhooks))

    async def dispatch(self, event: dict) -> None:
        """POST event to all webhooks whose event filter matches the decision."""
        if not self._webhooks:
            return
        decision = event.get("decision", "allow")
        import httpx
        async with httpx.AsyncClient(timeout=10.0) as client:
            for wh in self._webhooks:
                if decision in (wh.get("events") or []):
                    try:
                        await client.post(wh["url"], json=event)
                        log.debug("Dispatched alert to %s", wh["url"])
                    except Exception:
                        log.warning("Webhook dispatch failed for %s", wh["url"])
