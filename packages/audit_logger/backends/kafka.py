"""Kafka event bus backend (aiokafka).

Requires: pip install aiokafka>=0.10

Environment variables (when selected via EVENT_BUS_BACKEND=kafka):
    KAFKA_BOOTSTRAP_SERVERS  — comma-separated brokers, e.g. localhost:9092
    KAFKA_TOPIC              — topic name (default: kshetra.audit)
    KAFKA_CONSUMER_GROUP     — consumer group ID (default: kshetra-gateway)
    KAFKA_SASL_MECHANISM     — optional: PLAIN, SCRAM-SHA-256, SCRAM-SHA-512
    KAFKA_SASL_USERNAME      — optional SASL credentials
    KAFKA_SASL_PASSWORD      — optional SASL credentials
"""
from __future__ import annotations

import json
import logging
from typing import Any

from .base import EventBusBackend

log = logging.getLogger(__name__)

try:
    from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
    _KAFKA_AVAILABLE = True
except ImportError:
    _KAFKA_AVAILABLE = False


class KafkaBackend(EventBusBackend):
    """Publishes via AIOKafkaProducer; consumes via AIOKafkaConsumer with manual commit."""

    def __init__(
        self,
        bootstrap_servers: str,
        topic: str = "kshetra.audit",
        consumer_group: str = "kshetra-gateway",
        sasl_mechanism: str | None = None,
        sasl_username: str | None = None,
        sasl_password: str | None = None,
    ) -> None:
        if not _KAFKA_AVAILABLE:
            raise ImportError("aiokafka is not installed. Run: pip install aiokafka>=0.10")
        self._servers = bootstrap_servers
        self._topic = topic
        self._group = consumer_group
        self._sasl = dict(
            sasl_mechanism=sasl_mechanism,
            sasl_plain_username=sasl_username,
            sasl_plain_password=sasl_password,
        ) if sasl_mechanism else {}
        self._producer: Any = None
        self._consumer: Any = None
        self._pending: list[tuple[str, dict, Any]] = []  # (offset_str, event, tp_offset)

    async def _get_producer(self) -> Any:
        if self._producer is None:
            self._producer = AIOKafkaProducer(
                bootstrap_servers=self._servers, **self._sasl
            )
            await self._producer.start()
        return self._producer

    async def _get_consumer(self) -> Any:
        if self._consumer is None:
            self._consumer = AIOKafkaConsumer(
                self._topic,
                bootstrap_servers=self._servers,
                group_id=self._group,
                enable_auto_commit=False,
                **self._sasl,
            )
            await self._consumer.start()
        return self._consumer

    async def emit(self, event: dict) -> None:
        producer = await self._get_producer()
        await producer.send_and_wait(self._topic, json.dumps(event, default=str).encode())

    async def read_batch(self, batch_size: int = 100) -> list[tuple[str, dict]]:
        consumer = await self._get_consumer()
        records = await consumer.getmany(timeout_ms=500, max_records=batch_size)
        result: list[tuple[str, dict]] = []
        for tp, messages in records.items():
            for msg in messages:
                offset_key = f"{tp.partition}:{msg.offset}"
                event = json.loads(msg.value)
                self._pending.append((offset_key, event, (tp, msg.offset)))
                result.append((offset_key, event))
        return result

    async def ack(self, ids: list[str]) -> None:
        id_set = set(ids)
        remaining = []
        for offset_key, event, tp_offset in self._pending:
            if offset_key in id_set:
                tp, offset = tp_offset
                await self._consumer.commit({tp: offset + 1})
            else:
                remaining.append((offset_key, event, tp_offset))
        self._pending = remaining

    async def close(self) -> None:
        if self._producer:
            await self._producer.stop()
            self._producer = None
        if self._consumer:
            await self._consumer.stop()
            self._consumer = None
