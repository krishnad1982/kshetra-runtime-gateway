"""Unit tests for the audit-logger package — schema, emitter, retention."""
from __future__ import annotations

import hashlib
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from audit_logger import AuditEmitter, AuditEvent, RetentionManager
from audit_logger.backends import NullStorageBackend, PostgresBackend, RedisStreamBackend

# ---------------------------------------------------------------------------
# AuditEvent — schema
# ---------------------------------------------------------------------------

def test_audit_event_fields_defaults():
    event = AuditEvent(
        agent_id="agent-1",
        agent_type="maf",
        action_type="tool_call",
        policy_matched="block-dangerous-tool",
        decision="deny",
        severity="high",
        latency_ms=1.5,
    )
    assert event.agent_id == "agent-1"
    assert event.decision == "deny"
    assert event.payload is None
    assert event.metadata == {}
    assert len(event.event_id) == 36   # UUID4
    assert "T" in event.timestamp     # ISO8601
    assert event.department == "default"
    assert event.policy_version is None


def test_audit_event_payload_hash():
    payload = {"key": "value", "ssn": "123-45-6789"}
    event = AuditEvent(
        agent_id="a", agent_type="maf", action_type="tool_call",
        policy_matched=None, decision="allow", severity="low",
        latency_ms=0.5, payload=payload,
    )
    expected = hashlib.sha256(
        json.dumps(payload, default=str, sort_keys=True).encode()
    ).hexdigest()
    assert event.payload_hash == expected


def test_audit_event_to_dict_excludes_plaintext_payload():
    event = AuditEvent(
        agent_id="a", agent_type="maf", action_type="file_write",
        policy_matched=None, decision="allow", severity="low",
        latency_ms=0.2, payload={"secret": "mysecret"},
    )
    d = event.to_dict()
    assert "payload" not in d
    assert "payload_hash" in d
    assert d["payload_hash"] == event.payload_hash


def test_audit_event_to_dict_keys():
    event = AuditEvent(
        agent_id="a", agent_type="maf", action_type="http_request",
        policy_matched="no-external-data", decision="deny", severity="critical",
        latency_ms=3.7, metadata={"alert": True},
        department="finance", policy_version="1.2.0",
    )
    d = event.to_dict()
    for key in ("event_id", "timestamp", "agent_id", "agent_type", "action_type",
                "policy_matched", "decision", "severity", "payload_hash",
                "latency_ms", "metadata", "department", "policy_version"):
        assert key in d, f"Missing key: {key}"
    assert d["department"] == "finance"
    assert d["policy_version"] == "1.2.0"


def test_audit_event_none_payload_hash_is_stable():
    e1 = AuditEvent(
        agent_id="a", agent_type="maf", action_type="tool_call",
        policy_matched=None, decision="allow", severity="low", latency_ms=0.0,
    )
    e2 = AuditEvent(
        agent_id="a", agent_type="maf", action_type="tool_call",
        policy_matched=None, decision="allow", severity="low", latency_ms=0.0,
    )
    assert e1.payload_hash == e2.payload_hash


# ---------------------------------------------------------------------------
# AuditEmitter — Redis Streams integration
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_redis():
    r = AsyncMock()
    r.xadd = AsyncMock(return_value=b"1-0")
    r.xrange = AsyncMock(return_value=[])
    r.xdel = AsyncMock(return_value=1)
    return r


@pytest.fixture
def emitter(mock_redis):
    return AuditEmitter(RedisStreamBackend(mock_redis), NullStorageBackend())


@pytest.fixture
def sample_event():
    return AuditEvent(
        agent_id="agent-x", agent_type="maf", action_type="tool_call",
        policy_matched="block-tool", decision="deny", severity="high",
        latency_ms=2.1,
    )


def _pool_with_conn(mock_conn: AsyncMock) -> MagicMock:
    """Return a mock asyncpg pool whose acquire() is an async context manager."""
    mock_pool = MagicMock()

    @asynccontextmanager
    async def _acquire():
        yield mock_conn

    mock_pool.acquire = _acquire
    return mock_pool


async def test_emit_calls_xadd(emitter, mock_redis, sample_event):
    await emitter.emit(sample_event)
    mock_redis.xadd.assert_called_once()
    stream_key, fields = mock_redis.xadd.call_args[0]
    assert stream_key == "kshetra:audit"
    data = json.loads(fields["data"])
    assert data["agent_id"] == "agent-x"
    assert data["decision"] == "deny"
    assert "payload" not in data


async def test_flush_to_postgres_empty_stream(emitter, mock_redis):
    mock_redis.xrange.return_value = []
    count = await emitter.flush_to_store()
    assert count == 0
    mock_redis.xdel.assert_not_called()


async def test_flush_to_postgres_inserts_and_deletes(mock_redis, sample_event):
    event_dict = sample_event.to_dict()
    raw = json.dumps(event_dict, default=str).encode()
    mock_redis.xrange.return_value = [
        (b"1-0", {b"data": raw}),
        (b"2-0", {b"data": raw}),
    ]

    mock_conn = AsyncMock()
    mock_pool = _pool_with_conn(mock_conn)

    # Build emitter with a real PostgresBackend so we can verify the DB insert path
    pg_backend = PostgresBackend(mock_pool)
    emitter = AuditEmitter(RedisStreamBackend(mock_redis), pg_backend)

    count = await emitter.flush_to_store()
    assert count == 2
    mock_conn.executemany.assert_called_once()
    mock_redis.xdel.assert_not_called()  # ack() is a no-op; MAXLEN trimming handles cleanup


async def test_flush_to_postgres_respects_batch_size(emitter, mock_redis):
    mock_redis.xrange.return_value = []
    await emitter.flush_to_store(batch_size=10)
    mock_redis.xrange.assert_called_once_with("kshetra:audit", count=10)


# ---------------------------------------------------------------------------
# RetentionManager
# ---------------------------------------------------------------------------

def test_retention_cutoff_is_correct():
    mgr = RetentionManager(retention_days=30)
    before = datetime.now(UTC) - timedelta(days=30)
    cutoff = mgr.cutoff()
    after = datetime.now(UTC) - timedelta(days=30)
    assert before <= cutoff <= after


async def test_retention_prune_deletes_old_events():
    mgr = RetentionManager(retention_days=90)
    mock_conn = AsyncMock()
    mock_conn.execute = AsyncMock(return_value="DELETE 7")
    mock_pool = _pool_with_conn(mock_conn)

    deleted = await mgr.prune(mock_pool)
    assert deleted == 7
    mock_conn.execute.assert_called_once()
    sql, cutoff = mock_conn.execute.call_args[0]
    assert "DELETE FROM audit_events" in sql
    assert "timestamp" in sql


async def test_retention_prune_returns_zero_when_none_deleted():
    mgr = RetentionManager(retention_days=90)
    mock_conn = AsyncMock()
    mock_conn.execute = AsyncMock(return_value="DELETE 0")
    mock_pool = _pool_with_conn(mock_conn)

    deleted = await mgr.prune(mock_pool)
    assert deleted == 0
