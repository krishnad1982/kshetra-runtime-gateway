"""Tests for M8 pluggable event bus and storage backends."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from audit_logger import AuditEmitter, AuditEvent
from audit_logger.backends import (
    PostgresBackend,
    RedisStreamBackend,
    SplunkHECBackend,
    TimescaleBackend,
    get_event_bus,
    get_storage_backend,
)
from audit_logger.backends.azure_event_hubs import AzureEventHubsBackend
from audit_logger.backends.kafka import KafkaBackend
from audit_logger.backends.kinesis import KinesisBackend

# ── helpers ──────────────────────────────────────────────────────────────────

def _sample_event() -> dict:
    return AuditEvent(
        agent_id="agent-test",
        agent_type="maf",
        action_type="tool_call",
        policy_matched=None,
        decision="allow",
        severity="low",
        latency_ms=1.0,
        payload={"tool": "bash"},
        metadata={"env": "test"},
    ).to_dict()


def _make_redis_mock(messages: list | None = None) -> MagicMock:
    redis = MagicMock()
    encoded_msgs = []
    for ev in (messages or []):
        msg_id = b"1234567890-0"
        fields = {b"data": json.dumps(ev, default=str).encode()}
        encoded_msgs.append((msg_id, fields))
    redis.xadd = AsyncMock()
    redis.xrange = AsyncMock(return_value=encoded_msgs)
    redis.xdel = AsyncMock()
    redis.aclose = AsyncMock()
    return redis


# ── RedisStreamBackend ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_redis_emit_calls_xadd():
    redis = _make_redis_mock()
    backend = RedisStreamBackend(redis)
    ev = _sample_event()
    await backend.emit(ev)
    redis.xadd.assert_called_once()
    call_args = redis.xadd.call_args
    assert call_args[0][0] == "kshetra:audit"
    payload = json.loads(call_args[0][1]["data"])
    assert payload["agent_id"] == "agent-test"


@pytest.mark.asyncio
async def test_redis_read_batch_returns_events():
    ev = _sample_event()
    redis = _make_redis_mock(messages=[ev])
    backend = RedisStreamBackend(redis)
    batch = await backend.read_batch()
    assert len(batch) == 1
    msg_id, event = batch[0]
    assert event["agent_id"] == "agent-test"


@pytest.mark.asyncio
async def test_redis_ack_is_noop():
    # ack() is intentionally a no-op: MAXLEN trimming on xadd() replaces explicit xdel
    # so the WebSocket cursor never races with the flush loop.
    redis = _make_redis_mock()
    backend = RedisStreamBackend(redis)
    await backend.ack(["1234567890-0", "1234567890-1"])
    redis.xdel.assert_not_called()


@pytest.mark.asyncio
async def test_redis_ack_empty_ids_does_not_call_xdel():
    redis = _make_redis_mock()
    backend = RedisStreamBackend(redis)
    await backend.ack([])
    redis.xdel.assert_not_called()


# ── PostgresBackend ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_postgres_write_batch_executes_insert():
    conn = AsyncMock()
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=MagicMock(__aenter__=AsyncMock(return_value=conn), __aexit__=AsyncMock())
    )
    backend = PostgresBackend(pool)
    ev = _sample_event()
    result = await backend.write_batch([ev])
    assert result == 1
    conn.executemany.assert_called_once()


@pytest.mark.asyncio
async def test_postgres_write_batch_empty_returns_zero():
    backend = PostgresBackend(MagicMock())
    assert await backend.write_batch([]) == 0


# ── TimescaleBackend ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_timescale_calls_create_hypertable_on_first_write():
    conn = AsyncMock()
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=MagicMock(__aenter__=AsyncMock(return_value=conn), __aexit__=AsyncMock())
    )
    backend = TimescaleBackend(pool)
    ev = _sample_event()
    await backend.write_batch([ev])
    # hypertable creation call should have happened
    calls = [str(c) for c in conn.execute.call_args_list]
    assert any("create_hypertable" in c for c in calls)


@pytest.mark.asyncio
async def test_timescale_hypertable_only_created_once():
    conn = AsyncMock()
    pool = MagicMock()
    pool.acquire = MagicMock(
        return_value=MagicMock(__aenter__=AsyncMock(return_value=conn), __aexit__=AsyncMock())
    )
    backend = TimescaleBackend(pool)
    ev = _sample_event()
    await backend.write_batch([ev])
    await backend.write_batch([ev])
    hypertable_calls = [c for c in conn.execute.call_args_list if "create_hypertable" in str(c)]
    assert len(hypertable_calls) == 1


# ── SplunkHECBackend ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_splunk_write_batch_posts_to_hec():
    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_client = AsyncMock()
    mock_client.post = AsyncMock(return_value=mock_response)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)

    backend = SplunkHECBackend(
        hec_url="https://splunk.example.com:8088/services/collector/event",
        token="test-token",
    )
    ev = _sample_event()
    with patch("audit_logger.backends.splunk_hec.httpx.AsyncClient", return_value=mock_client):
        result = await backend.write_batch([ev])
    assert result == 1
    mock_client.post.assert_called_once()
    call_kwargs = mock_client.post.call_args
    assert "Splunk test-token" in call_kwargs[1]["headers"]["Authorization"]


@pytest.mark.asyncio
async def test_splunk_write_batch_returns_zero_on_error():
    backend = SplunkHECBackend(hec_url="https://bad-host/", token="tok")
    with patch("audit_logger.backends.splunk_hec.httpx.AsyncClient") as mock_cls:
        mock_cls.return_value.__aenter__ = AsyncMock(side_effect=Exception("network error"))
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        result = await backend.write_batch([_sample_event()])
    assert result == 0


@pytest.mark.asyncio
async def test_splunk_write_batch_empty_returns_zero():
    backend = SplunkHECBackend(hec_url="https://x/", token="t")
    assert await backend.write_batch([]) == 0


# ── AzureEventHubsBackend ─────────────────────────────────────────────────────

def test_azure_event_hubs_unavailable_raises_import_error():
    with patch("audit_logger.backends.azure_event_hubs._AZURE_EH_AVAILABLE", False):
        with pytest.raises(ImportError, match="azure-eventhub"):
            AzureEventHubsBackend("conn-str")


@pytest.mark.asyncio
async def test_azure_event_hubs_ingest_and_read():
    with patch("audit_logger.backends.azure_event_hubs._AZURE_EH_AVAILABLE", True):
        backend = AzureEventHubsBackend.__new__(AzureEventHubsBackend)
        backend._connection_str = "conn"
        backend._eventhub_name = "hub"
        backend._consumer_group = "$Default"
        backend._producer = None
        backend._pending = []
        ev = _sample_event()
        backend.ingest("seq-1", ev)
        batch = await backend.read_batch()
        assert len(batch) == 1
        assert batch[0][0] == "seq-1"


@pytest.mark.asyncio
async def test_azure_event_hubs_ack_removes_from_pending():
    with patch("audit_logger.backends.azure_event_hubs._AZURE_EH_AVAILABLE", True):
        backend = AzureEventHubsBackend.__new__(AzureEventHubsBackend)
        backend._pending = [("seq-1", {}), ("seq-2", {})]
        await backend.ack(["seq-1"])
        assert len(backend._pending) == 1
        assert backend._pending[0][0] == "seq-2"


# ── KafkaBackend ──────────────────────────────────────────────────────────────

def test_kafka_unavailable_raises_import_error():
    with patch("audit_logger.backends.kafka._KAFKA_AVAILABLE", False):
        with pytest.raises(ImportError, match="aiokafka"):
            KafkaBackend("localhost:9092")


# ── KinesisBackend ────────────────────────────────────────────────────────────

def test_kinesis_unavailable_raises_import_error():
    with patch("audit_logger.backends.kinesis._KINESIS_AVAILABLE", False):
        with pytest.raises(ImportError, match="aiobotocore"):
            KinesisBackend()


# ── factory functions ─────────────────────────────────────────────────────────

def test_get_event_bus_redis(monkeypatch):
    monkeypatch.delenv("EVENT_BUS_BACKEND", raising=False)
    redis = MagicMock()
    bus = get_event_bus(redis_client=redis)
    assert isinstance(bus, RedisStreamBackend)


def test_get_event_bus_no_client_returns_in_memory(monkeypatch):
    monkeypatch.delenv("EVENT_BUS_BACKEND", raising=False)
    from audit_logger.backends.memory import InMemoryEventBus
    bus = get_event_bus(redis_client=None)
    assert isinstance(bus, InMemoryEventBus)


def test_get_event_bus_unknown_raises(monkeypatch):
    monkeypatch.setenv("EVENT_BUS_BACKEND", "nats")
    with pytest.raises(ValueError, match="nats"):
        get_event_bus(redis_client=MagicMock())


def test_get_storage_backend_postgres(monkeypatch):
    monkeypatch.delenv("STORAGE_BACKEND", raising=False)
    pool = MagicMock()
    store = get_storage_backend(pg_pool=pool)
    assert isinstance(store, PostgresBackend)


def test_get_storage_backend_timescale(monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "timescale")
    pool = MagicMock()
    store = get_storage_backend(pg_pool=pool)
    assert isinstance(store, TimescaleBackend)
    monkeypatch.delenv("STORAGE_BACKEND")


def test_get_storage_backend_no_pool_returns_logging(monkeypatch):
    monkeypatch.delenv("STORAGE_BACKEND", raising=False)
    from audit_logger.backends.memory import LoggingStorageBackend
    store = get_storage_backend(pg_pool=None)
    assert isinstance(store, LoggingStorageBackend)


def test_get_storage_backend_unknown_raises(monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "elasticsearch")
    with pytest.raises(ValueError, match="elasticsearch"):
        get_storage_backend(pg_pool=MagicMock())
    monkeypatch.delenv("STORAGE_BACKEND")


def test_get_storage_backend_splunk(monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "splunk")
    monkeypatch.setenv("SPLUNK_HEC_URL", "https://splunk/")
    monkeypatch.setenv("SPLUNK_HEC_TOKEN", "tok")
    store = get_storage_backend()
    assert isinstance(store, SplunkHECBackend)
    monkeypatch.delenv("STORAGE_BACKEND")


# ── AuditEmitter integration ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_emitter_emit_uses_event_bus():
    bus = MagicMock()
    bus.emit = AsyncMock()
    storage = MagicMock()
    storage.write_batch = AsyncMock(return_value=0)
    emitter = AuditEmitter(bus, storage)
    event = AuditEvent(
        agent_id="a1", agent_type="maf", action_type="tool_call",
        policy_matched=None, decision="allow", severity="low", latency_ms=0.5,
    )
    await emitter.emit(event)
    bus.emit.assert_called_once()
    emitted = bus.emit.call_args[0][0]
    assert emitted["agent_id"] == "a1"


@pytest.mark.asyncio
async def test_emitter_flush_to_store_round_trip():
    ev = _sample_event()
    bus = MagicMock()
    bus.read_batch = AsyncMock(return_value=[("id-1", ev)])
    bus.ack = AsyncMock()
    storage = MagicMock()
    storage.write_batch = AsyncMock(return_value=1)
    emitter = AuditEmitter(bus, storage)
    count = await emitter.flush_to_store()
    assert count == 1
    storage.write_batch.assert_called_once_with([ev])
    bus.ack.assert_called_once_with(["id-1"])


@pytest.mark.asyncio
async def test_emitter_flush_empty_bus_does_not_call_storage():
    bus = MagicMock()
    bus.read_batch = AsyncMock(return_value=[])
    storage = MagicMock()
    storage.write_batch = AsyncMock()
    emitter = AuditEmitter(bus, storage)
    count = await emitter.flush_to_store()
    assert count == 0
    storage.write_batch.assert_not_called()


@pytest.mark.asyncio
async def test_emitter_on_alert_fires_for_alert_events():
    bus = MagicMock()
    bus.emit = AsyncMock()
    storage = MagicMock()
    alert_calls: list[dict] = []

    async def capture_alert(event: dict) -> None:
        alert_calls.append(event)

    emitter = AuditEmitter(bus, storage, on_alert=capture_alert)
    event = AuditEvent(
        agent_id="a1", agent_type="maf", action_type="tool_call",
        policy_matched="deny-pii", decision="deny", severity="high",
        latency_ms=0.5, alert=True,
    )
    import asyncio
    await emitter.emit(event)
    await asyncio.sleep(0)  # let create_task run
    assert len(alert_calls) == 1
    assert alert_calls[0]["alert"] is True
