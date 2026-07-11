"""Tests for WebSocket /ws/events."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from main import app


def test_ws_connects_in_dev_mode(mock_redis):
    mock_redis.xread = AsyncMock(return_value=[])
    with TestClient(app) as client:
        app.state.redis = mock_redis
        with client.websocket_connect("/ws/events"):
            # No message — just confirm connection is accepted
            pass
    app.state.redis = None


def test_ws_receives_event(mock_redis):
    event_data = {"event_id": "e1", "decision": "deny", "agent_id": "a1"}
    raw = json.dumps(event_data).encode()

    call_count = 0

    async def _xread(streams, count, block):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return [(b"kshetra:audit", [(b"1-0", {b"data": raw})])]
        return []

    mock_redis.xread = _xread

    with TestClient(app) as client:
        app.state.redis = mock_redis
        with client.websocket_connect("/ws/events") as ws:
            data = ws.receive_json()
            assert data["event_id"] == "e1"
            assert data["decision"] == "deny"

    app.state.redis = None


def test_ws_rejects_missing_token_when_oidc_active(monkeypatch, mock_redis):
    monkeypatch.setenv("OIDC_ISSUER", "https://fake-issuer")
    with TestClient(app) as client:
        app.state.redis = mock_redis
        with client.websocket_connect("/ws/events") as ws:
            # Server should close with code 1008
            with pytest.raises(Exception):
                ws.receive_text()
    app.state.redis = None


def test_ws_redis_unavailable_sends_error():
    app.state.redis = None
    with TestClient(app) as client:
        with client.websocket_connect("/ws/events") as ws:
            data = ws.receive_json()
            assert "error" in data
    app.state.redis = None


def test_ws_clean_disconnect(mock_redis):
    mock_redis.xread = AsyncMock(return_value=[])
    with TestClient(app) as client:
        app.state.redis = mock_redis
        with client.websocket_connect("/ws/events"):
            pass  # just connect and disconnect — no exception expected
    app.state.redis = None
