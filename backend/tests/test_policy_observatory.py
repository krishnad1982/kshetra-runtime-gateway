"""Tests for GET /api/v1/policy-observatory and its 4 sub-routes."""
from __future__ import annotations

from unittest.mock import AsyncMock

# ── unified endpoint ──────────────────────────────────────────────────────────

def test_observatory_empty_without_db(client):
    resp = client.get("/api/v1/policy-observatory")
    assert resp.status_code == 200
    data = resp.json()
    assert data["policies"] == []
    assert data["agents_total"] == 0


def test_observatory_returns_full_data(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=5)
    conn.fetch = AsyncMock(side_effect=[
        # policy_rows
        [{"name": "block-pii", "total_fires": 10, "fires_today": 2,
          "agents_with_policy": 3, "last_fired": None, "decision": "deny"}],
        # gap_rows
        [{"agent_id": "a-unmatched", "department": "hr"}],
        # drift_rows
        [{"policy_version": "1.0.0", "agent_count": 4}],
    ])
    resp = client.get("/api/v1/policy-observatory")
    assert resp.status_code == 200
    data = resp.json()
    assert data["agents_total"] == 5
    assert data["policies"][0]["name"] == "block-pii"
    assert data["coverage_gaps"][0]["agent_id"] == "a-unmatched"
    assert data["version_drift"][0]["policy_version"] == "1.0.0"


# ── /coverage ─────────────────────────────────────────────────────────────────

def test_coverage_empty_without_db(client):
    resp = client.get("/api/v1/policy-observatory/coverage")
    assert resp.status_code == 200
    assert resp.json()["agents_total"] == 0


def test_coverage_returns_per_policy_counts(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=10)
    conn.fetch = AsyncMock(return_value=[
        {"name": "block-pii", "agents_with_policy": 7},
    ])
    resp = client.get("/api/v1/policy-observatory/coverage")
    assert resp.status_code == 200
    data = resp.json()
    assert data["agents_total"] == 10
    assert data["policies"][0]["name"] == "block-pii"
    assert data["policies"][0]["agents_with_policy"] == 7
    assert data["policies"][0]["agents_total"] == 10


# ── /effectiveness ────────────────────────────────────────────────────────────

def test_effectiveness_empty_without_db(client):
    resp = client.get("/api/v1/policy-observatory/effectiveness")
    assert resp.status_code == 200
    assert resp.json()["policies"] == []


def test_effectiveness_computes_deny_rate(client_with_db):
    client, conn = client_with_db
    conn.fetch = AsyncMock(return_value=[
        {
            "name": "block-pii",
            "total_fires": 100,
            "fires_today": 5,
            "deny_count": 30,
            "last_fired": None,
        },
    ])
    resp = client.get("/api/v1/policy-observatory/effectiveness")
    assert resp.status_code == 200
    policy = resp.json()["policies"][0]
    assert policy["deny_rate"] == 0.3
    assert policy["fires_today"] == 5


def test_effectiveness_deny_rate_zero_for_no_fires(client_with_db):
    client, conn = client_with_db
    conn.fetch = AsyncMock(return_value=[
        {
            "name": "allow-all",
            "total_fires": 0,
            "fires_today": 0,
            "deny_count": 0,
            "last_fired": None,
        },
    ])
    resp = client.get("/api/v1/policy-observatory/effectiveness")
    assert resp.json()["policies"][0]["deny_rate"] == 0.0


# ── /version-drift ────────────────────────────────────────────────────────────

def test_version_drift_empty_without_db(client):
    resp = client.get("/api/v1/policy-observatory/version-drift")
    assert resp.status_code == 200
    assert resp.json()["version_drift"] == []


def test_version_drift_returns_distribution(client_with_db):
    client, conn = client_with_db
    conn.fetch = AsyncMock(return_value=[
        {"policy_version": "1.2.0", "agent_count": 8},
        {"policy_version": "(unset)", "agent_count": 2},
    ])
    resp = client.get("/api/v1/policy-observatory/version-drift")
    data = resp.json()["version_drift"]
    assert len(data) == 2
    assert data[0]["policy_version"] == "1.2.0"


# ── /gaps ─────────────────────────────────────────────────────────────────────

def test_gaps_empty_without_db(client):
    resp = client.get("/api/v1/policy-observatory/gaps")
    assert resp.status_code == 200
    assert resp.json()["coverage_gaps"] == []


def test_gaps_returns_uncovered_agents(client_with_db):
    client, conn = client_with_db
    conn.fetch = AsyncMock(return_value=[
        {"agent_id": "gap-agent-1", "department": "finance"},
    ])
    resp = client.get("/api/v1/policy-observatory/gaps")
    gaps = resp.json()["coverage_gaps"]
    assert len(gaps) == 1
    assert gaps[0]["agent_id"] == "gap-agent-1"
