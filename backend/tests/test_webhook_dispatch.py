"""Tests for webhook dispatcher and webhook API endpoints."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from main import app

# ── WebhookDispatcher unit tests ─────────────────────────────────────────────

@pytest.mark.asyncio
async def test_dispatch_fires_on_matching_decision():
    from webhooks.dispatcher import WebhookDispatcher

    dispatcher = WebhookDispatcher()
    dispatcher._webhooks = [{"url": "https://example.com/hook", "events": ["deny"]}]

    event = {"decision": "deny", "agent_id": "a1", "alert": True}
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        await dispatcher.dispatch(event)
    mock_client.post.assert_awaited_once_with("https://example.com/hook", json=event)


@pytest.mark.asyncio
async def test_dispatch_skips_non_matching_decision():
    from webhooks.dispatcher import WebhookDispatcher

    dispatcher = WebhookDispatcher()
    dispatcher._webhooks = [{"url": "https://example.com/hook", "events": ["deny"]}]

    event = {"decision": "allow", "agent_id": "a1", "alert": False}
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        await dispatcher.dispatch(event)
    mock_client.post.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispatch_continues_on_http_error():
    from webhooks.dispatcher import WebhookDispatcher

    dispatcher = WebhookDispatcher()
    dispatcher._webhooks = [
        {"url": "https://bad.example/hook", "events": ["deny"]},
        {"url": "https://good.example/hook", "events": ["deny"]},
    ]

    event = {"decision": "deny", "agent_id": "a1"}
    with patch("httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.post.side_effect = [Exception("connection refused"), None]
        mock_client_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        await dispatcher.dispatch(event)
    # second webhook must still be attempted
    assert mock_client.post.await_count == 2


# ── Webhook API endpoint tests ────────────────────────────────────────────────

def test_list_webhooks_returns_rows(mock_pg_pool, mock_redis, mock_conn):
    mock_conn.fetch = AsyncMock(return_value=[
        {"webhook_id": "wh1", "url": "https://a.com", "events": ["deny"],
         "created_at": "2026-05-01T00:00:00Z", "active": True},
    ])
    with TestClient(app) as client:
        app.state.pg_pool = mock_pg_pool
        app.state.redis = mock_redis
        resp = client.get("/api/v1/webhooks")
    assert resp.status_code == 200
    assert len(resp.json()["webhooks"]) == 1
    app.state.pg_pool = None
    app.state.redis = None


def test_delete_webhook_deregisters(mock_pg_pool, mock_redis, mock_conn):
    mock_conn.execute = AsyncMock(return_value=None)
    mock_conn.fetch = AsyncMock(return_value=[])
    with TestClient(app) as client:
        app.state.pg_pool = mock_pg_pool
        app.state.redis = mock_redis
        app.state.webhook_dispatcher = MagicMock()
        app.state.webhook_dispatcher.load_from_db = AsyncMock()
        resp = client.delete("/api/v1/webhooks/wh1")
    assert resp.status_code == 204
    mock_conn.execute.assert_awaited_once()
    app.state.pg_pool = None
    app.state.redis = None
    app.state.webhook_dispatcher = None
