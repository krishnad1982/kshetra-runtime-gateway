"""Tests for GET /api/v1/approvals and POST /api/v1/approvals/{id}/approve|deny."""
from __future__ import annotations

from unittest.mock import AsyncMock


def test_approvals_empty_without_db(client):
    resp = client.get("/api/v1/approvals")
    assert resp.status_code == 200
    data = resp.json()
    assert data["approvals"] == []
    assert data["total"] == 0


def test_approvals_lists_rows(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=1)
    conn.fetch = AsyncMock(return_value=[{
        "id": "appr-1",
        "event_id": "evt-1",
        "agent_id": "agent-x",
        "department": "engineering",
        "status": "pending",
        "comment": None,
        "reviewed_by": None,
        "created_at": "2026-06-10T10:00:00+00:00",
        "resolved_at": None,
    }])
    resp = client.get("/api/v1/approvals")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 1
    assert data["approvals"][0]["status"] == "pending"


def test_approvals_filters_by_department(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=0)
    conn.fetch = AsyncMock(return_value=[])
    resp = client.get("/api/v1/approvals?department=finance&status=pending")
    assert resp.status_code == 200


def test_approvals_invalid_status_rejected(client):
    resp = client.get("/api/v1/approvals?status=invalid")
    assert resp.status_code == 422


def test_approve_request_updates_row(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "id": "appr-1",
        "status": "approved",
        "reviewed_by": "sub-123",
        "resolved_at": "2026-06-10T11:00:00+00:00",
    })
    resp = client.post(
        "/api/v1/approvals/appr-1/approve",
        json={"comment": "Looks good"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"


def test_approve_not_found_returns_404(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value=None)
    resp = client.post("/api/v1/approvals/missing/approve", json={})
    assert resp.status_code == 404


def test_deny_request_updates_row(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value={
        "id": "appr-2",
        "status": "denied",
        "reviewed_by": "sub-456",
        "resolved_at": "2026-06-10T11:05:00+00:00",
    })
    resp = client.post(
        "/api/v1/approvals/appr-2/deny",
        json={"reason": "Policy violation"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "denied"


def test_deny_not_found_returns_404(client_with_db):
    client, conn = client_with_db
    conn.fetchrow = AsyncMock(return_value=None)
    resp = client.post("/api/v1/approvals/missing/deny", json={})
    assert resp.status_code == 404


def test_approvals_no_db_approve_returns_503(client):
    resp = client.post("/api/v1/approvals/any/approve", json={})
    assert resp.status_code == 503


def test_approvals_pagination(client_with_db):
    client, conn = client_with_db
    conn.fetchval = AsyncMock(return_value=0)
    conn.fetch = AsyncMock(return_value=[])
    resp = client.get("/api/v1/approvals?page=3&page_size=10")
    assert resp.status_code == 200
    data = resp.json()
    assert data["page"] == 3
    assert data["page_size"] == 10
