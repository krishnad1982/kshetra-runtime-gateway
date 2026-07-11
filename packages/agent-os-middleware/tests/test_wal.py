"""Tests for wal.py — EventQueue implementations and build_queue() selector."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from kshetra.wal import DirectHTTPQueue, UnixSocketQueue, build_queue

# ---------------------------------------------------------------------------
# build_queue() — mode selection
# ---------------------------------------------------------------------------

def test_build_queue_returns_unix_when_socket_present():
    with patch("kshetra.wal._probe_socket", return_value=True):
        q = build_queue(dsn="http://kshetra/api/v1/ingest")
    assert isinstance(q, UnixSocketQueue)


def test_build_queue_returns_http_when_no_socket():
    with patch("kshetra.wal._probe_socket", return_value=False):
        q = build_queue(dsn="http://kshetra/api/v1/ingest")
    assert isinstance(q, DirectHTTPQueue)


def test_build_queue_returns_http_with_empty_dsn():
    with patch("kshetra.wal._probe_socket", return_value=False):
        q = build_queue(dsn="")
    assert isinstance(q, DirectHTTPQueue)


# ---------------------------------------------------------------------------
# DirectHTTPQueue — enqueue and drain
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_direct_http_queue_enqueue_buffers_event():
    q = DirectHTTPQueue(dsn="http://example.com/ingest")
    event = {"event_id": "abc", "decision": "allow"}
    await q.enqueue(event)
    assert q._queue.qsize() == 1


@pytest.mark.asyncio
async def test_direct_http_queue_flush_posts_to_dsn():
    q = DirectHTTPQueue(dsn="http://kshetra/api/v1/ingest")
    await q.enqueue({"event_id": "e1", "decision": "allow"})
    await q.enqueue({"event_id": "e2", "decision": "deny"})

    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=mock_resp)

    with patch("kshetra.wal.httpx.AsyncClient", return_value=mock_client):
        flushed = await q._flush_batch()

    assert flushed == 2
    mock_client.post.assert_called_once()
    call_kwargs = mock_client.post.call_args[1]
    assert "events" in call_kwargs["json"]
    assert len(call_kwargs["json"]["events"]) == 2


@pytest.mark.asyncio
async def test_direct_http_queue_requeues_on_failure():
    q = DirectHTTPQueue(dsn="http://kshetra/api/v1/ingest")
    await q.enqueue({"event_id": "e1"})

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(side_effect=Exception("network error"))

    with patch("kshetra.wal.httpx.AsyncClient", return_value=mock_client):
        result = await q._flush_batch()

    assert result == -1
    assert q._queue.qsize() == 1


@pytest.mark.asyncio
async def test_direct_http_queue_drain_empties_queue():
    q = DirectHTTPQueue(dsn="http://kshetra/api/v1/ingest")
    for i in range(3):
        await q.enqueue({"event_id": f"e{i}"})

    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=mock_resp)

    with patch("kshetra.wal.httpx.AsyncClient", return_value=mock_client):
        await q.drain(timeout=5.0)

    assert q._queue.empty()


@pytest.mark.asyncio
async def test_direct_http_queue_start_creates_task():
    q = DirectHTTPQueue(dsn="http://kshetra/api/v1/ingest")
    await q.start()
    assert q._task is not None
    await q.stop()


# ---------------------------------------------------------------------------
# DirectHTTPQueue — DSN Bearer auth extraction
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_dsn_with_api_key_sends_bearer_header():
    """API key embedded in DSN URL username must be extracted and sent as Bearer."""
    q = DirectHTTPQueue(dsn="http://mytoken@localhost:8000/api/v1/ingest")
    await q.enqueue({"event_id": "e1", "decision": "allow"})

    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=mock_resp)

    with patch("kshetra.wal.httpx.AsyncClient", return_value=mock_client):
        await q._flush_batch()

    call_kwargs = mock_client.post.call_args[1]
    assert call_kwargs["headers"].get("Authorization") == "Bearer mytoken"
    # Credentials must be stripped from the URL sent to httpx
    url_sent = mock_client.post.call_args[0][0] if mock_client.post.call_args[0] else call_kwargs.get("url", "")
    assert "mytoken" not in url_sent


@pytest.mark.asyncio
async def test_dsn_without_api_key_sends_no_auth_header():
    """Plain DSN with no credentials must not add an Authorization header."""
    q = DirectHTTPQueue(dsn="http://localhost:8000/api/v1/ingest")
    await q.enqueue({"event_id": "e2", "decision": "allow"})

    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=mock_resp)

    with patch("kshetra.wal.httpx.AsyncClient", return_value=mock_client):
        await q._flush_batch()

    call_kwargs = mock_client.post.call_args[1]
    assert "Authorization" not in call_kwargs["headers"]


# ---------------------------------------------------------------------------
# UnixSocketQueue — fallback on ack failure
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_unix_socket_queue_falls_back_on_connection_error():
    q = UnixSocketQueue(socket_path="/tmp/no-such.sock")
    await q.enqueue({"event_id": "x"})
    assert q._fallback.qsize() == 1
