"""H4 — Tests for GET /api/v1/departments and /departments/{id}."""
from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from main import app

# ── state cleanup ─────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _reset_app_state():
    yield
    app.state.pg_pool = None


# ── helpers ───────────────────────────────────────────────────────────────────

def _pool_with(conn):
    pool = MagicMock()

    @asynccontextmanager
    async def _acquire():
        yield conn

    pool.acquire = _acquire
    return pool


# ── tests ─────────────────────────────────────────────────────────────────────

def test_list_departments_empty():
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=[])
    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        resp = c.get("/api/v1/departments")
    assert resp.status_code == 200
    assert resp.json() == {"departments": []}


def test_list_departments_returns_rows():
    row = {
        "id": "finance",
        "name": "finance",
        "created_at": "2026-06-01",
        "agent_count": 3,
        "event_count": 120,
        "last_event_at": "2026-06-03",
    }
    conn = AsyncMock()
    conn.fetch = AsyncMock(return_value=[row])
    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        resp = c.get("/api/v1/departments")
    assert resp.status_code == 200
    depts = resp.json()["departments"]
    assert len(depts) == 1
    assert depts[0]["id"] == "finance"


def test_get_department_not_found():
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value=None)
    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        resp = c.get("/api/v1/departments/nonexistent")
    assert resp.status_code == 404


def test_get_department_returns_detail():
    dept_row = {"id": "engineering", "name": "engineering", "created_at": "2026-06-01"}
    agent_rows = [
        {
            "agent_id": "code-bot",
            "action_count": 50,
            "violation_count": 2,
            "avg_latency_ms": 0.08,
            "last_seen": "2026-06-03",
        }
    ]

    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value=dept_row)
    conn.fetch = AsyncMock(return_value=agent_rows)

    with TestClient(app) as c:
        app.state.pg_pool = _pool_with(conn)
        resp = c.get("/api/v1/departments/engineering")

    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == "engineering"
    assert len(body["agents"]) == 1
    assert body["agents"][0]["agent_id"] == "code-bot"
