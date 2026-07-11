"""Tests for M10 — Agent Runtime: ring assignment, kill switch, kill history."""
from __future__ import annotations

from unittest.mock import AsyncMock


def test_get_ring_no_db_returns_default(client):
    resp = client.get("/api/v1/agents/agent-x/ring")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ring_level"] == 3
    assert data["status"] == "unavailable"


def test_get_ring_returns_assignment(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={"ring_level": 1})
    resp = client.get("/api/v1/agents/trusted-agent/ring")
    assert resp.status_code == 200
    data = resp.json()
    assert data["ring_level"] == 1
    assert data["label"] == "standard"


def test_assign_ring_updates_level(client_with_db):
    client, conn = client_with_db
    # get_or_create call + update call
    conn.fetchrow = AsyncMock(side_effect=[
        {"agent_id": "agent-x", "did": None, "trust_score": 1.0, "ring_level": 3},
        {"agent_id": "agent-x", "ring_level": 2},
    ])
    conn.execute = AsyncMock()
    resp = client.post("/api/v1/agents/agent-x/ring", json={"ring_level": 2})
    assert resp.status_code == 200
    assert resp.json()["ring_level"] == 2
    assert resp.json()["label"] == "restricted"


def test_assign_invalid_ring_rejected(client_with_db):
    client, conn = client_with_db
    resp = client.post("/api/v1/agents/agent-x/ring", json={"ring_level": 99})
    assert resp.status_code == 422


def test_kill_switch_no_db_returns_503(client):
    resp = client.post("/api/v1/agents/agent-x/kill-switch", json={"action": "kill"})
    assert resp.status_code == 503


def test_kill_switch_kill_action(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "agent_id": "agent-x", "did": None, "trust_score": 1.0, "ring_level": 3,
    })
    conn.execute = AsyncMock()
    resp = client.post(
        "/api/v1/agents/agent-x/kill-switch",
        json={"action": "kill", "reason": "Policy breach"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["state"] == "killed"
    assert data["new_ring_level"] == 99


def test_kill_switch_restore_action(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "agent_id": "agent-x", "did": None, "trust_score": 1.0, "ring_level": 99,
    })
    conn.execute = AsyncMock()
    resp = client.post(
        "/api/v1/agents/agent-x/kill-switch",
        json={"action": "restore"},
    )
    assert resp.status_code == 200
    assert resp.json()["state"] == "active"


def test_kill_history_pagination(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=0)
    conn.fetch = AsyncMock(return_value=[])
    resp = client.get("/api/v1/agents/agent-x/kill-history?page=2&page_size=10")
    assert resp.status_code == 200
    data = resp.json()
    assert data["page"] == 2
    assert data["page_size"] == 10
