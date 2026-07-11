"""Tests for OIDC auth — dev bypass, token validation, RBAC enforcement."""
from __future__ import annotations

from unittest.mock import patch

from main import app


def test_dev_bypass_returns_200_without_token(client):
    """With no OIDC_ISSUER set, all requests are treated as admin."""
    resp = client.get("/api/v1/metrics/summary")
    assert resp.status_code == 200


def test_missing_token_returns_401_when_oidc_active(monkeypatch, client):
    monkeypatch.setenv("OIDC_ISSUER", "https://login.microsoftonline.com/tenant/v2.0")
    resp = client.get("/api/v1/metrics/summary")
    assert resp.status_code == 401


def test_malformed_token_returns_401(monkeypatch, client):
    monkeypatch.setenv("OIDC_ISSUER", "https://login.microsoftonline.com/tenant/v2.0")
    resp = client.get(
        "/api/v1/metrics/summary", headers={"Authorization": "Bearer not.a.jwt"}
    )
    assert resp.status_code == 401


def test_wrong_role_returns_403(monkeypatch, client):
    """read-only role cannot access /metrics/summary."""
    monkeypatch.setenv("OIDC_ISSUER", "https://fake-issuer")
    monkeypatch.setenv("OIDC_CLIENT_ID", "client-id")

    from auth.oidc import CurrentUser

    fake_user = CurrentUser(sub="u1", email="u@x.com", name="U", roles=["read-only"])

    async def _fake_validate(token, jwks, issuer, audience):
        return fake_user

    with patch("auth.oidc.validate_token", _fake_validate):
        resp = client.get(
            "/api/v1/metrics/summary", headers={"Authorization": "Bearer dummy"}
        )
    assert resp.status_code == 403


def test_valid_auditor_token_returns_200(monkeypatch, client):
    monkeypatch.setenv("OIDC_ISSUER", "https://fake-issuer")
    monkeypatch.setenv("OIDC_CLIENT_ID", "client-id")

    from auth.oidc import CurrentUser

    fake_user = CurrentUser(sub="u2", email="a@x.com", name="A", roles=["auditor"])

    async def _fake_validate(token, jwks, issuer, audience):
        return fake_user

    with patch("auth.oidc.validate_token", _fake_validate):
        resp = client.get(
            "/api/v1/metrics/summary", headers={"Authorization": "Bearer dummy"}
        )
    assert resp.status_code == 200


def test_fetch_jwks_calls_discovery_then_jwks_uri():
    import asyncio

    import httpx
    from auth.oidc import fetch_jwks

    async def run():
        transport = httpx.MockTransport(
            lambda req: (
                httpx.Response(200, json={"jwks_uri": "https://issuer/jwks"})
                if "openid-configuration" in str(req.url)
                else httpx.Response(200, json={"keys": [{"kid": "k1"}]})
            )
        )
        async with httpx.AsyncClient(transport=transport) as client:
            result = await fetch_jwks(client, "https://issuer")
        assert result == {"keys": [{"kid": "k1"}]}

    asyncio.run(run())


def test_unknown_kid_returns_401(monkeypatch, client):
    """Token with unknown kid in JWKS raises 401."""
    monkeypatch.setenv("OIDC_ISSUER", "https://fake-issuer")
    monkeypatch.setenv("OIDC_CLIENT_ID", "client-id")
    app.state.jwks = {"keys": []}  # no keys → unknown kid

    resp = client.get(
        "/api/v1/metrics/summary",
        headers={"Authorization": "Bearer eyJhbGciOiJSUzI1NiIsImtpZCI6InVua25vd24ifQ.e30.sig"},
    )
    assert resp.status_code == 401
    app.state.jwks = {}


def test_policies_accessible_to_read_only(monkeypatch, client, tmp_path):
    """GET /policies is accessible to read-only role."""
    monkeypatch.setenv("OIDC_ISSUER", "https://fake-issuer")
    monkeypatch.setenv("POLICY_PATH", str(tmp_path))

    from auth.oidc import CurrentUser

    fake_user = CurrentUser(sub="ro", email="r@x.com", name="R", roles=["read-only"])

    async def _fake_validate(token, jwks, issuer, audience):
        return fake_user

    with patch("auth.oidc.validate_token", _fake_validate):
        resp = client.get(
            "/api/v1/policies", headers={"Authorization": "Bearer dummy"}
        )
    assert resp.status_code == 200
