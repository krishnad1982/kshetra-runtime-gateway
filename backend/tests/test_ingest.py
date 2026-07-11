"""Tests for POST /api/v1/ingest — DSN auth, batch write, dept auto-register."""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock  # MagicMock used by _pool_with

import pytest
from fastapi.testclient import TestClient
from main import app

# ── state cleanup ─────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _reset_app_state():
    yield
    app.state.pg_pool = None
    app.state.storage = None
    app.state.emitter = None
    app.state.webhook_dispatcher = None


# ── helpers ───────────────────────────────────────────────────────────────────

def _pool_with(conn):
    pool = MagicMock()

    @asynccontextmanager
    async def _acquire():
        yield conn

    pool.acquire = _acquire
    return pool


def _make_event(**overrides) -> dict:
    base = {
        "event_id": str(uuid.uuid4()),
        "agent_id": "hr-agent",
        "agent_type": "maf",
        "action_type": "tool_call",
        "policy_matched": "none",
        "decision": "allow",
        "severity": "low",
        "payload_hash": "abc123",
        "latency_ms": 1.5,
        "department": "default",
    }
    return {**base, **overrides}


# ── auth ──────────────────────────────────────────────────────────────────────

def test_ingest_missing_auth_returns_401():
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value=None)
    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        app.state.storage = AsyncMock()
        resp = c.post("/api/v1/ingest", json={"events": [_make_event()]})
    assert resp.status_code == 401


def test_ingest_invalid_key_returns_401():
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value=None)  # key not found
    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        app.state.storage = AsyncMock()
        resp = c.post(
            "/api/v1/ingest",
            json={"events": [_make_event()]},
            headers={"Authorization": "Bearer bad-key"},
        )
    assert resp.status_code == 401


def test_ingest_valid_key_accepted():
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": "key-id"})  # any key validates
    conn.execute = AsyncMock()

    mock_storage = AsyncMock()
    mock_storage.write_batch = AsyncMock(return_value=1)

    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        app.state.storage = mock_storage
        app.state.webhook_dispatcher = None
        app.state.emitter = None
        resp = c.post(
            "/api/v1/ingest",
            json={"events": [_make_event()]},
            headers={"Authorization": "Bearer mytoken"},
        )
    assert resp.status_code == 202
    assert resp.json()["accepted"] == 1


# ── batch write ───────────────────────────────────────────────────────────────

def test_ingest_preserves_payload_hash():
    """payload_hash from SDK must not be recomputed."""
    original_hash = "sdk-computed-hash-abc"
    event = _make_event(payload_hash=original_hash)

    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": "k"})
    conn.execute = AsyncMock()

    written_batches: list = []
    mock_storage = AsyncMock()

    async def _capture(batch):
        written_batches.extend(batch)
        return len(batch)

    mock_storage.write_batch = AsyncMock(side_effect=_capture)

    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        app.state.storage = mock_storage
        app.state.webhook_dispatcher = None
        app.state.emitter = None
        c.post(
            "/api/v1/ingest",
            json={"events": [event]},
            headers={"Authorization": "Bearer anykey"},
        )

    assert written_batches[0]["payload_hash"] == original_hash


def test_ingest_no_storage_returns_zero():
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": "k"})
    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        app.state.storage = None
        app.state.emitter = None
        resp = c.post(
            "/api/v1/ingest",
            json={"events": [_make_event()]},
            headers={"Authorization": "Bearer key"},
        )
    assert resp.json()["accepted"] == 0


# ── department auto-registration ──────────────────────────────────────────────

def test_ingest_creates_approval_for_require_approval_decision():
    """Events with decision=require_approval must create an approvals row."""
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": "k"})
    conn.execute = AsyncMock()

    mock_storage = AsyncMock()
    mock_storage.write_batch = AsyncMock(return_value=1)

    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        app.state.storage = mock_storage
        app.state.webhook_dispatcher = None
        app.state.emitter = None
        c.post(
            "/api/v1/ingest",
            json={"events": [_make_event(decision="require_approval", department="legal")]},
            headers={"Authorization": "Bearer key"},
        )

    approval_inserts = [
        call for call in conn.execute.call_args_list
        if "approvals" in str(call)
    ]
    assert len(approval_inserts) >= 1


def test_ingest_auto_registers_new_department():
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": "k"})
    conn.execute = AsyncMock()

    mock_storage = AsyncMock()
    mock_storage.write_batch = AsyncMock(return_value=1)

    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        app.state.storage = mock_storage
        app.state.webhook_dispatcher = None
        app.state.emitter = None
        c.post(
            "/api/v1/ingest",
            json={"events": [_make_event(department="finance")]},
            headers={"Authorization": "Bearer key"},
        )

    dept_upserts = [
        call for call in conn.execute.call_args_list
        if "departments" in str(call)
    ]
    assert len(dept_upserts) >= 1
