"""Admin configuration endpoint — lets admins choose KMS, event bus, and storage backends.
Also manages DSN API keys for SDK ingest authentication.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
from pathlib import Path
from typing import Any

from auth import require_role
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

router = APIRouter(tags=["config"])

_ADMIN_RBAC = require_role("admin")

_CONFIG_FILE = Path(os.getenv("KSHETRA_CONFIG_PATH", "./config/kshetra.json"))

_DEFAULTS: dict[str, Any] = {
    "event_bus": {
        "backend": "redis",
        "options": {}
    },
    "storage": {
        "backend": "postgres",
        "options": {}
    },
    "kms": {
        "provider": "local",
        "options": {}
    },
}

_ALLOWED_EVENT_BUS = {"redis", "azure_event_hubs", "kafka", "kinesis"}
_ALLOWED_STORAGE = {"postgres", "timescale", "splunk", "azure_synapse"}
_ALLOWED_KMS = {"local", "azure_keyvault", "aws_kms", "hashicorp_vault"}


def _load() -> dict[str, Any]:
    if not _CONFIG_FILE.exists():
        return dict(_DEFAULTS)
    try:
        data = json.loads(_CONFIG_FILE.read_text(encoding="utf-8"))
        # Merge with defaults so new keys added in future releases are always present
        merged = dict(_DEFAULTS)
        for section, value in data.items():
            if section in merged and isinstance(merged[section], dict):
                merged[section] = {**merged[section], **value}
            else:
                merged[section] = value
        return merged
    except Exception:
        return dict(_DEFAULTS)


def _save(config: dict[str, Any]) -> None:
    _CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    _CONFIG_FILE.write_text(json.dumps(config, indent=2), encoding="utf-8")


class EventBusConfig(BaseModel):
    backend: str
    options: dict[str, str] = {}


class StorageConfig(BaseModel):
    backend: str
    options: dict[str, str] = {}


class KMSConfig(BaseModel):
    provider: str
    options: dict[str, str] = {}


class PlatformConfig(BaseModel):
    event_bus: EventBusConfig
    storage: StorageConfig
    kms: KMSConfig


@router.get("/config", dependencies=[_ADMIN_RBAC])
async def get_config() -> dict:
    """Return the current platform infrastructure configuration."""
    return _load()


@router.put("/config", dependencies=[_ADMIN_RBAC])
async def update_config(body: PlatformConfig) -> dict:
    """Update the platform infrastructure configuration.

    Changes take effect on the next service restart. The config is persisted
    to disk so it survives container restarts.
    """
    if body.event_bus.backend not in _ALLOWED_EVENT_BUS:
        raise HTTPException(
            status_code=422,
            detail=f"event_bus.backend must be one of {sorted(_ALLOWED_EVENT_BUS)}"
        )
    if body.storage.backend not in _ALLOWED_STORAGE:
        raise HTTPException(
            status_code=422,
            detail=f"storage.backend must be one of {sorted(_ALLOWED_STORAGE)}"
        )
    if body.kms.provider not in _ALLOWED_KMS:
        raise HTTPException(
            status_code=422,
            detail=f"kms.provider must be one of {sorted(_ALLOWED_KMS)}"
        )

    config = body.model_dump()
    _save(config)
    return {"saved": True, "config": config, "note": "Restart the service to apply changes."}


@router.patch("/config/event-bus", dependencies=[_ADMIN_RBAC])
async def set_event_bus(body: EventBusConfig) -> dict:
    """Update only the event bus backend."""
    if body.backend not in _ALLOWED_EVENT_BUS:
        raise HTTPException(
            status_code=422,
            detail=f"backend must be one of {sorted(_ALLOWED_EVENT_BUS)}"
        )
    config = _load()
    config["event_bus"] = body.model_dump()
    _save(config)
    return {"saved": True, "event_bus": config["event_bus"]}


@router.patch("/config/storage", dependencies=[_ADMIN_RBAC])
async def set_storage(body: StorageConfig) -> dict:
    """Update only the storage backend."""
    if body.backend not in _ALLOWED_STORAGE:
        raise HTTPException(
            status_code=422,
            detail=f"backend must be one of {sorted(_ALLOWED_STORAGE)}"
        )
    config = _load()
    config["storage"] = body.model_dump()
    _save(config)
    return {"saved": True, "storage": config["storage"]}


@router.patch("/config/kms", dependencies=[_ADMIN_RBAC])
async def set_kms(body: KMSConfig) -> dict:
    """Update only the KMS provider."""
    if body.provider not in _ALLOWED_KMS:
        raise HTTPException(
            status_code=422,
            detail=f"provider must be one of {sorted(_ALLOWED_KMS)}"
        )
    config = _load()
    config["kms"] = body.model_dump()
    _save(config)
    return {"saved": True, "kms": config["kms"]}


# ── DSN / API key management ──────────────────────────────────────────────────


class CreateDSNBody(BaseModel):
    team: str


@router.post("/config/dsn", dependencies=[_ADMIN_RBAC])
async def create_dsn(body: CreateDSNBody, request: Request) -> dict:
    """Generate a new DSN API key for a team.

    The plain-text key is returned once and never stored — only its SHA-256 hash
    is kept. Construct the full DSN as:
        https://{api_key}@<your-kshetra-host>/api/v1/ingest
    then store it in your team's secrets manager as KSHETRA_DSN.
    """
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    token = secrets.token_hex(32)
    key_hash = hashlib.sha256(token.encode()).hexdigest()

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "INSERT INTO api_keys (key_hash, team) VALUES ($1, $2) "
            "RETURNING id, team, created_at",
            key_hash, body.team,
        )

    return {
        "id": row["id"],
        "team": row["team"],
        "api_key": token,
        "created_at": str(row["created_at"]),
        "note": "Store this api_key securely — it will not be shown again.",
    }


@router.get("/config/dsn", dependencies=[_ADMIN_RBAC])
async def list_dsn(request: Request) -> dict:
    """List all active and revoked DSN tokens (keys are never returned)."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT id, team, created_at, active FROM api_keys ORDER BY created_at DESC"
        )
    return {"tokens": [dict(r) for r in rows]}


@router.delete("/config/dsn/{token_id}", dependencies=[_ADMIN_RBAC])
async def revoke_dsn(token_id: str, request: Request) -> dict:
    """Revoke a DSN API key. Events sent with this key will be rejected immediately."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    async with pool.acquire() as conn:
        result = await conn.fetchval(
            "UPDATE api_keys SET active = FALSE WHERE id = $1 AND active = TRUE RETURNING id",
            token_id,
        )

    if result is None:
        raise HTTPException(status_code=404, detail="Token not found or already revoked")
    return {"revoked": True, "id": token_id}
