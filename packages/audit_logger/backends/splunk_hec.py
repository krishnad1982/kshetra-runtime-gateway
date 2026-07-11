"""Splunk HTTP Event Collector (HEC) storage backend.

Requires: pip install httpx>=0.27 (already in backend requirements)

Environment variables (when selected via STORAGE_BACKEND=splunk):
    SPLUNK_HEC_URL    — e.g. https://splunk.example.com:8088/services/collector/event
    SPLUNK_HEC_TOKEN  — HEC token (Bearer auth)
    SPLUNK_INDEX      — optional: Splunk index name (default: kshetra)
    SPLUNK_SOURCE     — optional: source field (default: kshetra-gateway)
    SPLUNK_SOURCETYPE — optional: sourcetype field (default: kshetra:audit)
    SPLUNK_VERIFY_SSL — optional: set to "false" to disable TLS verification (dev only)
"""
from __future__ import annotations

import json
import logging

import httpx

from .base import StorageBackend

log = logging.getLogger(__name__)


class SplunkHECBackend(StorageBackend):
    """Sends audit events to Splunk via the HTTP Event Collector batch endpoint."""

    def __init__(
        self,
        hec_url: str,
        token: str,
        index: str = "kshetra",
        source: str = "kshetra-gateway",
        sourcetype: str = "kshetra:audit",
        verify_ssl: bool = True,
    ) -> None:
        self._url = hec_url
        self._token = token
        self._index = index
        self._source = source
        self._sourcetype = sourcetype
        self._verify_ssl = verify_ssl

    def _build_payload(self, events: list[dict]) -> str:
        lines = []
        for e in events:
            record = {
                "time": e.get("timestamp", ""),
                "host": "kshetra-gateway",
                "index": self._index,
                "source": self._source,
                "sourcetype": self._sourcetype,
                "event": e,
            }
            lines.append(json.dumps(record, default=str))
        return "\n".join(lines)

    async def write_batch(self, events: list[dict]) -> int:
        if not events:
            return 0
        payload = self._build_payload(events)
        headers = {
            "Authorization": f"Splunk {self._token}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(verify=self._verify_ssl, timeout=15.0) as client:
                resp = await client.post(self._url, content=payload, headers=headers)
                resp.raise_for_status()
                log.debug("Splunk HEC accepted %d events", len(events))
                return len(events)
        except Exception:
            log.exception("Splunk HEC write failed for %d events", len(events))
            return 0
