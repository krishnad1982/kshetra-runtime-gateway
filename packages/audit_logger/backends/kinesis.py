"""AWS Kinesis Data Streams event bus backend (aiobotocore).

Requires: pip install aiobotocore>=2.5

Environment variables (when selected via EVENT_BUS_BACKEND=kinesis):
    KINESIS_STREAM_NAME      — stream name (default: kshetra-audit)
    AWS_DEFAULT_REGION       — AWS region (default: us-east-1)
    AWS_ACCESS_KEY_ID        — optional; uses instance role / env chain if absent
    AWS_SECRET_ACCESS_KEY    — optional
    KINESIS_SHARD_ITERATOR_TYPE — LATEST | TRIM_HORIZON (default: LATEST)
"""
from __future__ import annotations

import json
import logging
from typing import Any

from .base import EventBusBackend

log = logging.getLogger(__name__)

try:
    import aiobotocore.session
    _KINESIS_AVAILABLE = True
except ImportError:
    _KINESIS_AVAILABLE = False


class KinesisBackend(EventBusBackend):
    """Publishes via PutRecord; reads via GetRecords with a per-shard iterator."""

    def __init__(
        self,
        stream_name: str = "kshetra-audit",
        region: str = "us-east-1",
        shard_iterator_type: str = "LATEST",
    ) -> None:
        if not _KINESIS_AVAILABLE:
            raise ImportError("aiobotocore is not installed. Run: pip install aiobotocore>=2.5")
        self._stream = stream_name
        self._region = region
        self._shard_iterator_type = shard_iterator_type
        self._session = aiobotocore.session.get_session()
        self._shard_iterators: dict[str, str] = {}
        self._pending: list[tuple[str, dict]] = []

    async def _client(self) -> Any:
        return self._session.create_client("kinesis", region_name=self._region)

    async def emit(self, event: dict) -> None:
        async with await self._client() as client:
            await client.put_record(
                StreamName=self._stream,
                Data=json.dumps(event, default=str).encode(),
                PartitionKey=event.get("agent_id", "default"),
            )

    async def _refresh_iterators(self, client: Any) -> None:
        if self._shard_iterators:
            return
        resp = await client.describe_stream(StreamName=self._stream)
        for shard in resp["StreamDescription"]["Shards"]:
            shard_id = shard["ShardId"]
            it_resp = await client.get_shard_iterator(
                StreamName=self._stream,
                ShardId=shard_id,
                ShardIteratorType=self._shard_iterator_type,
            )
            self._shard_iterators[shard_id] = it_resp["ShardIterator"]

    async def read_batch(self, batch_size: int = 100) -> list[tuple[str, dict]]:
        result: list[tuple[str, dict]] = []
        async with await self._client() as client:
            await self._refresh_iterators(client)
            for shard_id, iterator in list(self._shard_iterators.items()):
                try:
                    resp = await client.get_records(ShardIterator=iterator, Limit=batch_size)
                    self._shard_iterators[shard_id] = resp["NextShardIterator"]
                    for record in resp["Records"]:
                        seq = record["SequenceNumber"]
                        event = json.loads(record["Data"])
                        self._pending.append((seq, event))
                        result.append((seq, event))
                        if len(result) >= batch_size:
                            break
                except Exception:
                    log.exception("Kinesis read error on shard %s", shard_id)
        return result

    async def ack(self, ids: list[str]) -> None:
        id_set = set(ids)
        self._pending = [(i, e) for i, e in self._pending if i not in id_set]

    async def close(self) -> None:
        pass
