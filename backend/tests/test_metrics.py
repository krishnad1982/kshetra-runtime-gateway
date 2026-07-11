"""Tests for GET /api/v1/metrics/summary and GET /api/v1/metrics/trend."""
from __future__ import annotations

from unittest.mock import AsyncMock


def test_metrics_returns_zeros_without_db(client):
    resp = client.get("/api/v1/metrics/summary")
    assert resp.status_code == 200
    data = resp.json()
    for key in ("total_events", "allow", "deny", "redact", "violations_today", "active_agents"):
        assert key in data


def test_metrics_returns_db_values(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "total_events": 100, "allow": 80, "deny": 15,
        "redact": 5, "violations_today": 3, "active_agents": 7,
    })
    resp = client.get("/api/v1/metrics/summary")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_events"] == 100
    assert data["deny"] == 15
    assert data["active_agents"] == 7


def test_metrics_query_called_once(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "total_events": 0, "allow": 0, "deny": 0,
        "redact": 0, "violations_today": 0, "active_agents": 0,
    })
    client.get("/api/v1/metrics/summary")
    conn.fetchrow.assert_called_once()


def test_metrics_violations_today_field_present(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "total_events": 10, "allow": 8, "deny": 2,
        "redact": 0, "violations_today": 2, "active_agents": 2,
    })
    resp = client.get("/api/v1/metrics/summary")
    assert "violations_today" in resp.json()


def test_metrics_trend_returns_list_without_db(client):
    resp = client.get("/api/v1/metrics/trend")
    assert resp.status_code == 200
    assert resp.json()["trend"] == []


def test_metrics_trend_returns_db_rows(client_with_db):
    client, conn = client_with_db
    conn.fetch = AsyncMock(return_value=[
        {"day": "2026-05-20", "total": 42, "violations": 3},
        {"day": "2026-05-21", "total": 18, "violations": 1},
    ])
    resp = client.get("/api/v1/metrics/trend?days=7")
    assert resp.status_code == 200
    trend = resp.json()["trend"]
    assert len(trend) == 2
    assert trend[0]["total"] == 42
    assert trend[1]["violations"] == 1


def test_metrics_rbac_requires_auditor(monkeypatch, client):
    from unittest.mock import patch

    from auth.oidc import CurrentUser

    monkeypatch.setenv("OIDC_ISSUER", "https://fake-issuer")
    fake_user = CurrentUser(sub="ro", email=None, name=None, roles=["read-only"])

    async def _fv(token, jwks, issuer, audience):
        return fake_user

    with patch("auth.oidc.validate_token", _fv):
        resp = client.get("/api/v1/metrics/summary", headers={"Authorization": "Bearer x"})
    assert resp.status_code == 403
