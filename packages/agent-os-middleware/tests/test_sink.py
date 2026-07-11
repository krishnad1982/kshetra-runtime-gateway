"""Tests for KshetraEventSink — AGT GovernanceEvent → WAL queue bridge."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from agent_os import GovernanceEvent, GovernanceEventKind, SinkExportResult
from kshetra.sink import KshetraEventSink


def _make_queue() -> AsyncMock:
    q = AsyncMock()
    q.enqueue = AsyncMock()
    return q


def _make_event(**overrides) -> GovernanceEvent:
    base = {
        "event_id": "evt-001",
        "kind": GovernanceEventKind.POLICY_CHECK,
        "agent_id": "test-agent",
        "decision": "allow",
        "severity": "low",
        "policy_name": "baseline",
        "latency_ms": 1.5,
        "attributes": {"agent_type": "maf", "department": "finance", "payload_hash": "abc123"},
    }
    return GovernanceEvent(**{**base, **overrides})


# ── field mapping ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_emit_maps_event_id():
    q = _make_queue()
    sink = KshetraEventSink(q, department="default")
    sink.emit([_make_event(event_id="unique-id-42")])
    await asyncio.sleep(0)  # let create_task run
    args = q.enqueue.call_args[0][0]
    assert args["event_id"] == "unique-id-42"


@pytest.mark.asyncio
async def test_emit_maps_agent_id_and_decision():
    q = _make_queue()
    sink = KshetraEventSink(q, department="default")
    sink.emit([_make_event(agent_id="hr-bot", decision="deny")])
    await asyncio.sleep(0)
    args = q.enqueue.call_args[0][0]
    assert args["agent_id"] == "hr-bot"
    assert args["decision"] == "deny"


@pytest.mark.asyncio
async def test_emit_injects_department():
    q = _make_queue()
    sink = KshetraEventSink(q, department="engineering")
    sink.emit([_make_event()])
    await asyncio.sleep(0)
    args = q.enqueue.call_args[0][0]
    assert args["department"] == "engineering"


@pytest.mark.asyncio
async def test_emit_injects_policy_version():
    q = _make_queue()
    sink = KshetraEventSink(q, department="default", policy_version="1.2.3")
    sink.emit([_make_event()])
    await asyncio.sleep(0)
    args = q.enqueue.call_args[0][0]
    assert args["policy_version"] == "1.2.3"


@pytest.mark.asyncio
async def test_emit_maps_policy_name_to_policy_matched():
    q = _make_queue()
    sink = KshetraEventSink(q, department="default")
    sink.emit([_make_event(policy_name="block-pii")])
    await asyncio.sleep(0)
    args = q.enqueue.call_args[0][0]
    assert args["policy_matched"] == "block-pii"


@pytest.mark.asyncio
async def test_emit_maps_latency_ms():
    q = _make_queue()
    sink = KshetraEventSink(q, department="default")
    sink.emit([_make_event(latency_ms=42.5)])
    await asyncio.sleep(0)
    args = q.enqueue.call_args[0][0]
    assert args["latency_ms"] == 42.5


@pytest.mark.asyncio
async def test_emit_maps_payload_hash_from_attributes():
    q = _make_queue()
    sink = KshetraEventSink(q, department="default")
    evt = _make_event(attributes={"payload_hash": "sha256-xyz", "agent_type": "maf"})
    sink.emit([evt])
    await asyncio.sleep(0)
    args = q.enqueue.call_args[0][0]
    assert args["payload_hash"] == "sha256-xyz"


@pytest.mark.asyncio
async def test_emit_alert_true_for_critical_severity():
    q = _make_queue()
    sink = KshetraEventSink(q, department="default")
    sink.emit([_make_event(severity="critical")])
    await asyncio.sleep(0)
    args = q.enqueue.call_args[0][0]
    assert args["alert"] is True


@pytest.mark.asyncio
async def test_emit_alert_false_for_low_severity():
    q = _make_queue()
    sink = KshetraEventSink(q, department="default")
    sink.emit([_make_event(severity="low")])
    await asyncio.sleep(0)
    args = q.enqueue.call_args[0][0]
    assert args["alert"] is False


# ── return value + batch ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_emit_returns_success():
    q = _make_queue()
    sink = KshetraEventSink(q, department="default")
    result = sink.emit([_make_event()])
    assert result == SinkExportResult.SUCCESS


@pytest.mark.asyncio
async def test_emit_enqueues_each_event_separately():
    q = _make_queue()
    sink = KshetraEventSink(q, department="default")
    sink.emit([_make_event(event_id="e1"), _make_event(event_id="e2")])
    await asyncio.sleep(0)
    assert q.enqueue.call_count == 2


# ── no-loop fallback ─────────────────────────────────────────────────────────

def test_emit_outside_loop_with_stored_loop_uses_threadsafe():
    q = _make_queue()
    loop = asyncio.new_event_loop()
    try:
        sink = KshetraEventSink(q, department="default", loop=loop)
        with patch("asyncio.run_coroutine_threadsafe") as mock_rct:
            sink.emit([_make_event()])
            mock_rct.assert_called_once()
            _, call_loop = mock_rct.call_args[0]
            assert call_loop is loop
    finally:
        loop.close()
