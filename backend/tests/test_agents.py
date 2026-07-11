"""Tests for GET /api/v1/agents and GET /api/v1/agents/{id}/stats."""
from __future__ import annotations

from unittest.mock import AsyncMock


def test_agents_empty_without_db(client):
    resp = client.get("/api/v1/agents")
    assert resp.status_code == 200
    data = resp.json()
    assert data["agents"] == []


def test_agents_returns_db_rows(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=1)
    conn.fetch = AsyncMock(return_value=[{
        "agent_id": "agent-1",
        "action_count": 50,
        "last_seen": "2026-01-01T00:00:00+00:00",
        "violation_count": 3,
        "avg_latency_ms": 1.2,
        "agent_types": ["maf"],
        "ring_level": 1,
    }])
    resp = client.get("/api/v1/agents")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["agents"][0]["agent_id"] == "agent-1"
    assert data["agents"][0]["ring_level"] == 1


def test_agents_query_joins_agent_identities_for_ring_level(client_with_db):
    """Regression guard: the board's list endpoint must surface ring_level from
    agent_identities, or Assign Ring / Kill / Suspend never move an agent's card
    across ring columns on the dashboard (it silently always falls back to 3)."""
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=0)
    conn.fetch = AsyncMock(return_value=[])
    client.get("/api/v1/agents")
    query = conn.fetch.call_args[0][0]
    assert "agent_identities" in query
    assert "ring_level" in query


def test_agent_stats_returns_404_when_not_found(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value=None)
    resp = client.get("/api/v1/agents/nonexistent/stats")
    assert resp.status_code == 404


def test_agent_stats_returns_full_breakdown(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "agent_id": "a1", "total_actions": 100, "allowed": 90,
        "violations": 8, "redacted": 2, "avg_latency_ms": 1.5,
        "max_latency_ms": 10.0, "min_latency_ms": 0.5,
        "last_seen": "2026-01-01T00:00:00+00:00",
        "first_seen": "2025-01-01T00:00:00+00:00",
    })
    resp = client.get("/api/v1/agents/a1/stats")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_actions"] == 100
    assert data["violations"] == 8


def test_agents_pagination(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=0)
    conn.fetch = AsyncMock(return_value=[])
    resp = client.get("/api/v1/agents?page=2&page_size=5")
    assert resp.status_code == 200
    data = resp.json()
    assert data["page"] == 2


def test_agent_health_score_not_found(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={"total": 0, "violations": 0, "latency_p99": None, "last_seen": None})
    resp = client.get("/api/v1/agents/nonexistent/health-score")
    assert resp.status_code == 404


def test_agent_health_score_perfect(client_with_db):
    from datetime import UTC, datetime
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "total": 100,
        "violations": 0,
        "latency_p99": 0.0,
        "last_seen": datetime.now(UTC),
    })
    resp = client.get("/api/v1/agents/a1/health-score")
    assert resp.status_code == 200
    data = resp.json()
    assert data["score"] == 100.0
    assert data["components"]["violation_rate"] == 0.0


def test_agent_health_score_penalises_violations(client_with_db):
    from datetime import UTC, datetime
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "total": 100,
        "violations": 100,    # 100 % deny → -40 pts
        "latency_p99": 0.0,
        "last_seen": datetime.now(UTC),
    })
    resp = client.get("/api/v1/agents/a2/health-score")
    assert resp.status_code == 200
    assert resp.json()["score"] == 60.0


def test_agent_health_score_no_db(client):
    resp = client.get("/api/v1/agents/a1/health-score")
    assert resp.status_code == 200
    assert resp.json()["score"] is None


def test_agents_rbac_requires_auditor(monkeypatch, client):
    from unittest.mock import patch

    from auth.oidc import CurrentUser

    monkeypatch.setenv("OIDC_ISSUER", "https://fake-issuer")
    fake_user = CurrentUser(sub="ro", email=None, name=None, roles=["read-only"])

    async def _fv(token, jwks, issuer, audience):
        return fake_user

    with patch("auth.oidc.validate_token", _fv):
        resp = client.get("/api/v1/agents", headers={"Authorization": "Bearer x"})
    assert resp.status_code == 403
