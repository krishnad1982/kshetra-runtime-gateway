"""Backend registry and factory functions for event bus and storage."""
from __future__ import annotations

import os
from typing import Any

from .azure_event_hubs import AzureEventHubsBackend
from .azure_synapse import AzureSynapseBackend
from .base import EventBusBackend, NullStorageBackend, StorageBackend
from .kafka import KafkaBackend
from .kinesis import KinesisBackend
from .memory import InMemoryEventBus, LoggingStorageBackend
from .postgres import PostgresBackend
from .redis_stream import RedisStreamBackend
from .splunk_hec import SplunkHECBackend
from .timescale import TimescaleBackend

__all__ = [
    "EventBusBackend",
    "StorageBackend",
    "NullStorageBackend",
    "InMemoryEventBus",
    "LoggingStorageBackend",
    "RedisStreamBackend",
    "AzureEventHubsBackend",
    "KafkaBackend",
    "KinesisBackend",
    "PostgresBackend",
    "TimescaleBackend",
    "SplunkHECBackend",
    "AzureSynapseBackend",
    "get_event_bus",
    "get_storage_backend",
]


def _load_platform_config() -> dict:
    """Read persisted admin config from kshetra.json, fall back to empty dict."""
    import json
    from pathlib import Path
    path = Path(os.getenv("KSHETRA_CONFIG_PATH", "./config/kshetra.json"))
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def get_event_bus(redis_client: Any = None) -> EventBusBackend:
    """Construct the event bus backend.

    Priority: ENV var > admin config file > auto-detect (redis if client provided, else memory).
    """
    platform = _load_platform_config()
    default = "redis" if redis_client else "memory"
    backend = (
        os.getenv("EVENT_BUS_BACKEND")
        or platform.get("event_bus", {}).get("backend")
        or default
    ).lower()

    if backend == "memory":
        return InMemoryEventBus()

    if backend == "redis":
        if redis_client is None:
            raise ValueError("redis_client is required for the Redis event bus backend")
        return RedisStreamBackend(redis_client)

    if backend == "azure_event_hubs":
        return AzureEventHubsBackend(
            connection_str=os.environ["EVENT_HUBS_CONNECTION_STR"],
            eventhub_name=os.getenv("EVENT_HUB_NAME", "kshetra-audit"),
            consumer_group=os.getenv("EVENT_HUBS_CONSUMER_GROUP", "$Default"),
        )

    if backend == "kafka":
        return KafkaBackend(
            bootstrap_servers=os.environ["KAFKA_BOOTSTRAP_SERVERS"],
            topic=os.getenv("KAFKA_TOPIC", "kshetra.audit"),
            consumer_group=os.getenv("KAFKA_CONSUMER_GROUP", "kshetra-gateway"),
            sasl_mechanism=os.getenv("KAFKA_SASL_MECHANISM"),
            sasl_username=os.getenv("KAFKA_SASL_USERNAME"),
            sasl_password=os.getenv("KAFKA_SASL_PASSWORD"),
        )

    if backend == "kinesis":
        return KinesisBackend(
            stream_name=os.getenv("KINESIS_STREAM_NAME", "kshetra-audit"),
            region=os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
            shard_iterator_type=os.getenv("KINESIS_SHARD_ITERATOR_TYPE", "LATEST"),
        )

    raise ValueError(
        f"Unknown EVENT_BUS_BACKEND={backend!r}. "
        "Supported: redis, azure_event_hubs, kafka, kinesis"
    )


def get_storage_backend(pg_pool: Any = None) -> StorageBackend:
    """Construct the storage backend.

    Priority: ENV var > admin config file > auto-detect (postgres if pool provided, else logging).
    """
    platform = _load_platform_config()
    default = "postgres" if pg_pool else "logging"
    backend = (
        os.getenv("STORAGE_BACKEND")
        or platform.get("storage", {}).get("backend")
        or default
    ).lower()

    if backend == "logging":
        return LoggingStorageBackend()

    if backend == "postgres":
        if pg_pool is None:
            raise ValueError("pg_pool is required for the Postgres storage backend")
        return PostgresBackend(pg_pool)

    if backend == "timescale":
        if pg_pool is None:
            raise ValueError("pg_pool is required for the TimescaleDB storage backend")
        return TimescaleBackend(pg_pool)

    if backend == "splunk":
        return SplunkHECBackend(
            hec_url=os.environ["SPLUNK_HEC_URL"],
            token=os.environ["SPLUNK_HEC_TOKEN"],
            index=os.getenv("SPLUNK_INDEX", "kshetra"),
            source=os.getenv("SPLUNK_SOURCE", "kshetra-gateway"),
            sourcetype=os.getenv("SPLUNK_SOURCETYPE", "kshetra:audit"),
            verify_ssl=os.getenv("SPLUNK_VERIFY_SSL", "true").lower() != "false",
        )

    if backend == "azure_synapse":
        return AzureSynapseBackend(
            account_name=os.environ["AZURE_STORAGE_ACCOUNT_NAME"],
            container=os.getenv("AZURE_STORAGE_CONTAINER", "kshetra-audit"),
            folder=os.getenv("AZURE_STORAGE_FOLDER", "events"),
            account_key=os.getenv("AZURE_STORAGE_ACCOUNT_KEY"),
        )

    raise ValueError(
        f"Unknown STORAGE_BACKEND={backend!r}. "
        "Supported: postgres, timescale, splunk, azure_synapse"
    )
