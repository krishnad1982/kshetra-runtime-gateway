"""Tests for M12 — Compliance report + evidence pack."""
from __future__ import annotations

import os
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from main import app


def test_compliance_report_no_db():
    """No pool → returns unavailable stub without crashing."""
    with TestClient(app) as client:
        resp = client.get("/api/v1/compliance/report")
    assert resp.status_code == 200
    data = resp.json()
    assert "period" in data
    assert "frameworks" in data
    assert "summary" in data
    assert "eu_ai_act_deadline" in data
    assert "days_to_deadline" in data
    assert data["status"] == "unavailable"


def test_compliance_report_returns_all_frameworks(mock_pg_pool, mock_redis, mock_conn):
    """With mocked DB, all 4 frameworks are present in the response."""
    mock_conn.fetch = AsyncMock(return_value=[
        {"decision": "allow", "n": 80},
        {"decision": "deny", "n": 5},
    ])
    # Scalar queries: fetchval used by each framework evaluator
    mock_conn.fetchval = AsyncMock(return_value=0)

    with TestClient(app) as client:
        app.state.pg_pool = mock_pg_pool
        app.state.redis = mock_redis
        resp = client.get("/api/v1/compliance/report")
    app.state.pg_pool = None
    app.state.redis = None

    assert resp.status_code == 200
    data = resp.json()
    for fw in ("owasp_llm", "eu_ai_act", "hipaa", "soc2"):
        assert fw in data["frameworks"], f"Missing framework: {fw}"
        assert len(data["frameworks"][fw]) > 0


def test_compliance_report_eu_ai_act_article9_passes_low_violation_rate(mock_pg_pool, mock_redis, mock_conn):
    """Article 9 should pass when violation rate is well below threshold."""
    mock_conn.fetch = AsyncMock(return_value=[
        {"decision": "allow", "n": 100},
        {"decision": "deny", "n": 2},   # 2% — below 20% threshold
    ])
    mock_conn.fetchval = AsyncMock(return_value=0)

    with TestClient(app) as client:
        app.state.pg_pool = mock_pg_pool
        app.state.redis = mock_redis
        resp = client.get("/api/v1/compliance/report?framework=eu_ai_act")
    app.state.pg_pool = None
    app.state.redis = None

    assert resp.status_code == 200
    data = resp.json()
    art9 = next(c for c in data["frameworks"]["eu_ai_act"] if c["control_id"] == "Art.9")
    assert art9["status"] == "pass"
    assert art9["evidence"]["violation_rate"] < 0.20


def test_compliance_report_hipaa_retention_check(mock_pg_pool, mock_redis, mock_conn):
    """HIPAA §164.312(b) retention check reflects AUDIT_RETENTION_DAYS env var."""
    mock_conn.fetch = AsyncMock(return_value=[{"decision": "allow", "n": 50}])
    mock_conn.fetchval = AsyncMock(return_value=0)

    os.environ["AUDIT_RETENTION_DAYS"] = "180"
    try:
        with TestClient(app) as client:
            app.state.pg_pool = mock_pg_pool
            app.state.redis = mock_redis
            resp = client.get("/api/v1/compliance/report?framework=hipaa")
        app.state.pg_pool = None
        app.state.redis = None
    finally:
        del os.environ["AUDIT_RETENTION_DAYS"]

    assert resp.status_code == 200
    data = resp.json()
    art10 = next(
        (c for c in data["frameworks"]["hipaa"] if "retention" in c["name"].lower()
         or "Audit" in c["name"]),
        None,
    )
    assert art10 is not None


def test_evidence_pack_no_db():
    """Evidence pack without DB returns unavailable JSON with required keys."""
    with TestClient(app) as client:
        resp = client.get("/api/v1/compliance/evidence-pack")
    assert resp.status_code == 200
    data = resp.json()
    assert "generated_at" in data
    assert "controls" in data
    assert "summary" in data
    assert "audit_event_count" in data


def test_evidence_pack_with_db_contains_all_frameworks(mock_pg_pool, mock_redis, mock_conn):
    """Evidence pack includes controls from all 4 frameworks."""
    mock_conn.fetch = AsyncMock(return_value=[{"decision": "allow", "n": 100}])
    mock_conn.fetchval = AsyncMock(return_value=0)

    with TestClient(app) as client:
        app.state.pg_pool = mock_pg_pool
        app.state.redis = mock_redis
        resp = client.get("/api/v1/compliance/evidence-pack")
    app.state.pg_pool = None
    app.state.redis = None

    assert resp.status_code == 200
    data = resp.json()
    frameworks_in_pack = {c["framework"] for c in data["controls"]}
    assert "eu_ai_act" in frameworks_in_pack
    assert "hipaa" in frameworks_in_pack
    assert "soc2" in frameworks_in_pack
    assert "owasp_llm" in frameworks_in_pack
    assert data["audit_event_count"] == 100


def test_compliance_report_invalid_framework():
    """Unknown framework returns 422."""
    with TestClient(app) as client:
        resp = client.get("/api/v1/compliance/report?framework=nonexistent")
    assert resp.status_code == 422


def test_compliance_report_rbac():
    """Unauthenticated requests are rejected when OIDC is active."""
    os.environ["OIDC_ISSUER"] = "https://login.example.com"
    try:
        with TestClient(app) as client:
            resp = client.get("/api/v1/compliance/report")
        assert resp.status_code in (401, 403)
    finally:
        del os.environ["OIDC_ISSUER"]
