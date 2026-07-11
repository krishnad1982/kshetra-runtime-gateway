"""Tests for POST /api/v1/webhooks."""
from __future__ import annotations

from unittest.mock import AsyncMock


def test_webhook_without_db_returns_created(client):
    resp = client.post("/api/v1/webhooks", json={"url": "https://example.com/hook"})
    assert resp.status_code == 201
    assert resp.json()["created"] is True


def test_webhook_with_db_inserts(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "webhook_id": "wh-1",
        "url": "https://example.com/hook",
        "events": ["deny"],
        "created_at": "2026-01-01T00:00:00+00:00",
    })
    resp = client.post("/api/v1/webhooks", json={"url": "https://example.com/hook"})
    assert resp.status_code == 201
    data = resp.json()
    assert data["webhook_id"] == "wh-1"
    conn.fetchrow.assert_called_once()


def test_webhook_invalid_url_returns_422(client):
    resp = client.post("/api/v1/webhooks", json={"url": "not-a-url"})
    assert resp.status_code == 422


def test_webhook_rbac_requires_policy_editor(monkeypatch, client):
    from unittest.mock import patch

    from auth.oidc import CurrentUser

    monkeypatch.setenv("OIDC_ISSUER", "https://fake-issuer")
    fake_user = CurrentUser(sub="a", email=None, name=None, roles=["auditor"])

    async def _fv(token, jwks, issuer, audience):
        return fake_user

    with patch("auth.oidc.validate_token", _fv):
        resp = client.post(
            "/api/v1/webhooks",
            json={"url": "https://example.com/hook"},
            headers={"Authorization": "Bearer x"},
        )
    assert resp.status_code == 403
