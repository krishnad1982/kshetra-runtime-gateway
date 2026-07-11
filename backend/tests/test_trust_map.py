"""Tests for M9 — Agent Mesh trust-map, trust-score, A2A log, impersonation alerts."""
from __future__ import annotations

from unittest.mock import AsyncMock


def test_trust_map_empty_without_db(client):
    resp = client.get("/api/v1/trust-map")
    assert resp.status_code == 200
    data = resp.json()
    assert data["nodes"] == []
    assert data["edges"] == []
    assert data["status"] == "unavailable"


def test_trust_map_returns_nodes_and_edges(client_with_db):
    client, conn = client_with_db
    conn.fetch = AsyncMock(side_effect=[
        # identity rows
        [{"agent_id": "agent-a", "did": "did:key:z6Mk", "trust_score": 0.9, "ring_level": 1}],
        # event agents
        [{"agent_id": "agent-a"}, {"agent_id": "agent-b"}],
        # a2a rows
        [{"caller_id": "agent-a", "callee_id": "agent-b", "call_count": 3}],
    ])
    resp = client.get("/api/v1/trust-map")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_agents"] == 2
    assert len(data["edges"]) == 1
    assert data["edges"][0]["count"] == 3


def test_trust_score_returns_did_and_score(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "agent_id": "agent-a",
        "did": "did:key:z6Mk",
        "trust_score": 0.95,
        "ring_level": 1,
        "registered_at": "2026-06-01T00:00:00+00:00",
    })
    resp = client.get("/api/v1/agents/agent-a/trust-score")
    assert resp.status_code == 200
    data = resp.json()
    assert data["trust_score"] == 0.95
    assert data["did"] == "did:key:z6Mk"


def test_trust_score_unknown_agent_returns_404(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value=None)
    resp = client.get("/api/v1/agents/ghost/trust-score")
    assert resp.status_code == 404


def test_register_agent_creates_identity(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "agent_id": "new-agent",
        "did": "did:key:zNew",
        "trust_score": 1.0,
        "ring_level": 3,
        "registered_at": "2026-06-24T00:00:00+00:00",
    })
    resp = client.post(
        "/api/v1/agents/new-agent/register",
        json={"did": "did:key:zNew", "trust_score": 1.0, "ring_level": 3},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["did"] == "did:key:zNew"


def test_register_invalid_ring_level_rejected(client_with_db):
    client, conn = client_with_db
    resp = client.post(
        "/api/v1/agents/agent-x/register",
        json={"ring_level": 5},
    )
    assert resp.status_code == 422


def test_impersonation_alerts_empty_without_db(client):
    resp = client.get("/api/v1/impersonation-alerts")
    assert resp.status_code == 200
    assert resp.json()["alerts"] == []


def test_impersonation_alerts_lists_rows(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=1)
    conn.fetch = AsyncMock(return_value=[{
        "id": "alert-1",
        "agent_id": "agent-a",
        "suspected_caller": "agent-b",
        "confidence": 0.87,
        "resolved": False,
        "created_at": "2026-06-24T00:00:00+00:00",
    }])
    resp = client.get("/api/v1/impersonation-alerts")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["alerts"][0]["confidence"] == 0.87
