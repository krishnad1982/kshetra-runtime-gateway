"""Tests for GET /api/v1/violations."""
from __future__ import annotations

from unittest.mock import AsyncMock


def test_violations_empty_without_db(client):
    resp = client.get("/api/v1/violations")
    assert resp.status_code == 200
    data = resp.json()
    assert data["violations"] == []
    assert data["total"] == 0


def test_violations_returns_db_rows(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=1)
    conn.fetch = AsyncMock(return_value=[{
        "event_id": "abc", "decision": "deny", "agent_id": "a1",
        "action_type": "tool_call", "severity": "high",
        "timestamp": "2026-01-01T00:00:00+00:00", "latency_ms": 1.0,
        "policy_matched": "block", "payload_hash": "x", "agent_type": "maf",
        "metadata": {},
    }])
    resp = client.get("/api/v1/violations")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["violations"][0]["event_id"] == "abc"


def test_violations_agent_id_filter(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=0)
    conn.fetch = AsyncMock(return_value=[])
    client.get("/api/v1/violations?agent_id=agent-x")
    # verify the query was called (filter passed as param)
    conn.fetchval.assert_called_once()


def test_violations_pagination(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=0)
    conn.fetch = AsyncMock(return_value=[])
    resp = client.get("/api/v1/violations?page=2&page_size=10")
    assert resp.status_code == 200
    data = resp.json()
    assert data["page"] == 2
    assert data["page_size"] == 10


def test_violations_rbac_requires_auditor(monkeypatch, client):
    from unittest.mock import patch

    from auth.oidc import CurrentUser

    monkeypatch.setenv("OIDC_ISSUER", "https://fake-issuer")
    fake_user = CurrentUser(sub="ro", email=None, name=None, roles=["read-only"])

    async def _fv(token, jwks, issuer, audience):
        return fake_user

    with patch("auth.oidc.validate_token", _fv):
        resp = client.get("/api/v1/violations", headers={"Authorization": "Bearer x"})
    assert resp.status_code == 403
