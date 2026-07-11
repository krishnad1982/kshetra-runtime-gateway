"""POST /api/v1/ingest — SDK event ingestion endpoint.

Receives batches of audit events from GovernedAgent instances (via DirectHTTPQueue
or the Kshetra Collector sidecar). Authenticates with a DSN Bearer token, writes
events directly to the storage backend (preserving the SDK-computed payload_hash),
and auto-registers any new departments.

DSN format:  https://{api_key}@kshetra.company.com/api/v1/ingest
SDK sends:   Authorization: Bearer {api_key}

Events bypass the event bus and go straight to storage because:
  - They are already fully formed governance records.
  - payload_hash was computed by the SDK from the original prompt; recomputing
    from a None payload would produce a wrong hash.
  - Idempotency is guaranteed by ON CONFLICT (event_id) DO NOTHING in storage.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel

log = logging.getLogger(__name__)

router = APIRouter(tags=["ingest"])


class IngestPayload(BaseModel):
    events: list[dict[str, Any]]


async def _validate_api_key(authorization: str | None, pool: Any) -> None:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    key = authorization.removeprefix("Bearer ").strip()
    key_hash = hashlib.sha256(key.encode()).hexdigest()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id FROM api_keys WHERE key_hash = $1 AND active = TRUE", key_hash
        )
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid or inactive API key")


def _normalize(raw: dict) -> dict:
    """Coerce an incoming event dict to storage-ready format, preserving payload_hash."""
    return {
        "event_id": str(raw.get("event_id") or uuid.uuid4()),
        "timestamp": str(raw.get("timestamp") or datetime.now(UTC).isoformat()),
        "agent_id": str(raw.get("agent_id", "unknown")),
        "agent_type": str(raw.get("agent_type", "custom")),
        "action_type": str(raw.get("action_type", "unknown")),
        "policy_matched": raw.get("policy_matched"),
        "decision": str(raw.get("decision", "allow")),
        "severity": str(raw.get("severity", "low")),
        "payload_hash": str(raw.get("payload_hash", "")),
        "latency_ms": float(raw.get("latency_ms", 0)),
        "metadata": raw.get("metadata") or {},
        "encrypted_payload": None,
        "alert": bool(raw.get("alert", False)),
        "department": str(raw.get("department", "default")),
        "policy_version": raw.get("policy_version"),
    }


@router.post("/ingest", status_code=202)
async def ingest_events(
    body: IngestPayload,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict:
    """Accept a batch of audit events from a GovernedAgent SDK instance.

    Returns 202 immediately. Events are written directly to the storage backend
    (bypassing the event bus) so the SDK-computed payload_hash is preserved.
    Idempotent — duplicate event_ids are silently ignored.
    """
    pool = getattr(request.app.state, "pg_pool", None)

    # Auth is skipped in dev mode when the DB isn't available
    if pool is not None:
        await _validate_api_key(authorization, pool)

    storage = getattr(request.app.state, "storage", None)
    if storage is None:
        log.warning("Ingest received %d events but storage is unavailable", len(body.events))
        return {"accepted": 0, "dropped": len(body.events)}

    normalized: list[dict] = []
    dropped = 0
    departments: set[str] = set()

    for raw in body.events:
        try:
            e = _normalize(raw)
            normalized.append(e)
            departments.add(e["department"])
        except Exception:
            log.warning("Malformed ingest event dropped: %s", raw.get("event_id"), exc_info=True)
            dropped += 1

    written = 0
    if normalized:
        written = await storage.write_batch(normalized)

    # Publish to Redis stream for Live Events WebSocket (non-blocking, best-effort)
    event_bus = getattr(request.app.state, "event_bus", None)
    if event_bus:
        for e in normalized:
            asyncio.create_task(event_bus.emit(e))

    # Fire alert webhooks for alert-flagged events (best-effort, non-blocking)
    dispatcher = getattr(request.app.state, "webhook_dispatcher", None)
    if dispatcher:
        for e in normalized:
            if e.get("alert"):
                asyncio.create_task(dispatcher.dispatch(e))

    # Auto-register any departments seen for the first time
    if pool and departments:
        async with pool.acquire() as conn:
            for dept in departments:
                await conn.execute(
                    "INSERT INTO departments (id, name) VALUES ($1, $1) ON CONFLICT DO NOTHING",
                    dept,
                )

    # Create approval records for events that require human review
    pending_approval = [e for e in normalized if e["decision"] == "require_approval"]
    if pool and pending_approval:
        approval_webhook_url = os.getenv("KSHETRA_APPROVAL_WEBHOOK_URL", "")
        async with pool.acquire() as conn:
            for e in pending_approval:
                await conn.execute(
                    """
                    INSERT INTO approvals (event_id, agent_id, department)
                    VALUES ($1, $2, $3)
                    ON CONFLICT DO NOTHING
                    """,
                    e["event_id"], e["agent_id"], e["department"],
                )
                if approval_webhook_url:
                    row = await conn.fetchrow(
                        "SELECT id FROM approvals WHERE event_id = $1", e["event_id"]
                    )
                    if row:
                        approval_id = row["id"]
                        payload = {
                            "event": "approval_required",
                            "approval_id": approval_id,
                            "event_id": e["event_id"],
                            "agent_id": e["agent_id"],
                            "department": e["department"],
                            "policy_name": (e.get("metadata") or {}).get("policy_matched", "unknown"),
                            "approve_url": f"POST /api/v1/approvals/{approval_id}/approve",
                            "deny_url": f"POST /api/v1/approvals/{approval_id}/deny",
                        }
                        asyncio.create_task(_fire_approval_webhook(approval_webhook_url, payload))

    return {"accepted": written, "dropped": dropped + (len(normalized) - written)}


async def _fire_approval_webhook(url: str, payload: dict) -> None:
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(url, json=payload)
    except Exception as exc:
        log.warning("Approval webhook delivery failed (%s)", exc)
