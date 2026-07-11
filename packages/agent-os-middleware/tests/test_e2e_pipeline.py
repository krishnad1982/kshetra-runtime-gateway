"""End-to-end pipeline test: GovernanceRunner → KshetraEventSink → WAL → ingest.

Exercises the full path without a live DB or network:
  GovernanceRunner.guard_prompt()
    → PolicyEvaluator.evaluate()
    → KshetraEventSink.emit([GovernanceEvent])
    → DirectHTTPQueue.enqueue(event_dict)
    → DirectHTTPQueue._flush_batch() → httpx.post(clean_dsn, Authorization: Bearer dev)

Asserts the shape of the dict reaching the ingest endpoint and the Bearer header.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from kshetra.decision import Decision, DecisionResult
from kshetra.runner import GovernanceRunner
from kshetra.wal import DirectHTTPQueue


def _make_mock_httpx_client():
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(return_value=mock_resp)
    return mock_client


def _runner(dsn: str, department: str) -> GovernanceRunner:
    with patch("kshetra.runner.build_queue", return_value=DirectHTTPQueue(dsn=dsn)), \
         patch("kshetra.runner._discover_policy_packages", return_value=[]):
        return GovernanceRunner(agent_id="e2e-test-agent", agent_type="custom", department=department)


@pytest.mark.asyncio
async def test_guard_prompt_enqueues_event_with_correct_shape(monkeypatch):
    dsn = "http://dev@localhost:8000/api/v1/ingest"
    r = _runner(dsn, "engineering")
    r._evaluator.evaluate = AsyncMock(return_value=DecisionResult(  # type: ignore[attr-defined]
        decision=Decision.ALLOW, policy_name=None, severity="low", alert=False))
    mock_client = _make_mock_httpx_client()

    with patch("kshetra.wal.httpx.AsyncClient", return_value=mock_client):
        await r.guard_prompt("Tell me about Python")
        await asyncio.sleep(0)
        await r._queue._flush_batch()

    mock_client.post.assert_called_once()
    events = mock_client.post.call_args[1]["json"]["events"]
    assert len(events) == 1
    e = events[0]
    for field in ("event_id", "timestamp", "agent_id", "decision", "severity",
                  "latency_ms", "department", "payload_hash", "action_type"):
        assert field in e, f"Missing field: {field}"
    assert e["decision"] == "allow"
    assert e["department"] == "engineering"
    assert e["agent_id"] == "e2e-test-agent"
    assert isinstance(e["latency_ms"], float)


@pytest.mark.asyncio
async def test_flush_sends_bearer_auth(monkeypatch):
    dsn = "http://dev@localhost:8000/api/v1/ingest"
    r = _runner(dsn, "default")
    r._evaluator.evaluate = AsyncMock(return_value=DecisionResult(  # type: ignore[attr-defined]
        decision=Decision.ALLOW, policy_name=None, severity="low", alert=False))
    mock_client = _make_mock_httpx_client()

    with patch("kshetra.wal.httpx.AsyncClient", return_value=mock_client):
        await r.guard_prompt("hello")
        await asyncio.sleep(0)
        await r._queue._flush_batch()

    call_kwargs = mock_client.post.call_args[1]
    assert call_kwargs["headers"].get("Authorization") == "Bearer dev"
    url_posted = mock_client.post.call_args[0][0] if mock_client.post.call_args[0] else ""
    assert "dev@" not in url_posted


@pytest.mark.asyncio
async def test_deny_emits_deny_event_then_raises(monkeypatch):
    dsn = "http://dev@localhost:8000/api/v1/ingest"
    r = _runner(dsn, "hr")
    r._evaluator.evaluate = AsyncMock(return_value=DecisionResult(  # type: ignore[attr-defined]
        decision=Decision.DENY, policy_name="block-pii", severity="critical", alert=True))
    mock_client = _make_mock_httpx_client()

    with patch("kshetra.wal.httpx.AsyncClient", return_value=mock_client):
        with pytest.raises(PermissionError, match="block-pii"):
            await r.guard_prompt("SSN: 123-45-6789")
        await asyncio.sleep(0)
        await r._queue._flush_batch()

    assert mock_client.post.called
    events = mock_client.post.call_args[1]["json"]["events"]
    assert len(events) == 1
    assert events[0]["decision"] == "deny"
    assert events[0]["department"] == "hr"
