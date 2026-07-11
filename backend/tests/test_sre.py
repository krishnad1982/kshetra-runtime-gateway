"""Tests for M11 — Agent SRE: SLO compliance, circuit breakers."""
from __future__ import annotations

from unittest.mock import AsyncMock


def test_sre_summary_no_db_returns_unavailable(client):
    resp = client.get("/api/v1/sre/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "unavailable"
    assert data["circuit_breakers"] == []


def test_sre_summary_returns_shape(client_with_db):
    client, conn = client_with_db
    conn.fetch = AsyncMock(side_effect=[
        # circuit_breakers
        [{"agent_id": "agent-a", "state": "closed", "failure_count": 0,
          "last_failure": None, "opened_at": None, "updated_at": "2026-06-24T00:00:00+00:00"}],
        # slos
        [{"agent_id": "agent-a", "metric": "violation_rate", "target": 0.05, "window_days": 30}],
    ])
    resp = client.get("/api/v1/sre/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert "circuit_breakers" in data
    assert data["cb_open"] == 0


def test_agent_slo_compliant(client_with_db):
    client, conn = client_with_db
    # SLO row defined for violation_rate
    conn.fetch = AsyncMock(return_value=[
        {"metric": "violation_rate", "target": 0.05, "window_days": 30}
    ])
    # Total events, violations
    conn.fetchval = AsyncMock(side_effect=[100, 2])  # 2% rate — compliant
    resp = client.get("/api/v1/agents/agent-a/slo")
    assert resp.status_code == 200
    data = resp.json()
    assert data["compliant"] is True
    assert data["metrics"][0]["metric"] == "violation_rate"
    assert data["metrics"][0]["current"] == 0.02


def test_agent_slo_non_compliant(client_with_db):
    client, conn = client_with_db
    conn.fetch = AsyncMock(return_value=[
        {"metric": "violation_rate", "target": 0.05, "window_days": 30}
    ])
    # 40% violation rate — non-compliant
    conn.fetchval = AsyncMock(side_effect=[100, 40])
    resp = client.get("/api/v1/agents/agent-a/slo")
    assert resp.status_code == 200
    data = resp.json()
    assert data["compliant"] is False


def test_define_slo_upserts(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "id": "slo-1",
        "agent_id": "agent-a",
        "metric": "violation_rate",
        "target": 0.03,
        "window_days": 30,
    })
    resp = client.post(
        "/api/v1/agents/agent-a/slo",
        json={"metric": "violation_rate", "target": 0.03, "window_days": 30},
    )
    assert resp.status_code == 200
    assert resp.json()["target"] == 0.03


def test_define_slo_invalid_metric_rejected(client_with_db):
    client, conn = client_with_db
    resp = client.post(
        "/api/v1/agents/agent-a/slo",
        json={"metric": "invalid_metric", "target": 0.05},
    )
    assert resp.status_code == 422


def test_circuit_breaker_trip(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "agent_id": "agent-a",
        "state": "open",
        "failure_count": 1,
        "opened_at": "2026-06-24T00:00:00+00:00",
    })
    resp = client.post(
        "/api/v1/agents/agent-a/circuit-breaker",
        json={"action": "trip"},
    )
    assert resp.status_code == 200
    assert resp.json()["state"] == "open"


def test_circuit_breaker_reset(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "agent_id": "agent-a",
        "state": "closed",
        "failure_count": 0,
        "opened_at": None,
    })
    resp = client.post(
        "/api/v1/agents/agent-a/circuit-breaker",
        json={"action": "reset"},
    )
    assert resp.status_code == 200
    assert resp.json()["state"] == "closed"
