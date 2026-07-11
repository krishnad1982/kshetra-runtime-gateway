"""Azure Synapse Analytics / Azure Data Lake Storage Gen2 storage backend.

Requires: pip install azure-storage-file-datalake>=12.14 azure-identity>=1.15

Writes NDJSON files to an ADLS Gen2 container; Azure Synapse can query them
via external tables or OPENROWSET. Each flush writes one file per batch.

Environment variables (when selected via STORAGE_BACKEND=azure_synapse):
    AZURE_STORAGE_ACCOUNT_NAME     — storage account name
    AZURE_STORAGE_CONTAINER        — container / filesystem name (default: kshetra-audit)
    AZURE_STORAGE_FOLDER           — folder prefix inside the container (default: events)
    AZURE_CLIENT_ID / AZURE_TENANT_ID / AZURE_CLIENT_SECRET — service principal auth
    AZURE_STORAGE_ACCOUNT_KEY      — optional: storage account key (alternative to SP auth)
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from .base import StorageBackend

log = logging.getLogger(__name__)

try:
    from azure.identity.aio import DefaultAzureCredential
    from azure.storage.filedatalake.aio import DataLakeServiceClient
    _ADLS_AVAILABLE = True
except ImportError:
    _ADLS_AVAILABLE = False


class AzureSynapseBackend(StorageBackend):
    """Appends NDJSON batches to ADLS Gen2 for ingestion by Azure Synapse Analytics."""

    def __init__(
        self,
        account_name: str,
        container: str = "kshetra-audit",
        folder: str = "events",
        account_key: str | None = None,
    ) -> None:
        if not _ADLS_AVAILABLE:
            raise ImportError(
                "azure-storage-file-datalake and azure-identity are not installed. "
                "Run: pip install azure-storage-file-datalake>=12.14 azure-identity>=1.15"
            )
        self._account_name = account_name
        self._container = container
        self._folder = folder
        self._account_key = account_key

    def _service_client(self) -> Any:
        url = f"https://{self._account_name}.dfs.core.windows.net"
        if self._account_key:
            return DataLakeServiceClient(account_url=url, credential=self._account_key)
        return DataLakeServiceClient(account_url=url, credential=DefaultAzureCredential())

    async def write_batch(self, events: list[dict]) -> int:
        if not events:
            return 0
        ndjson = "\n".join(json.dumps(e, default=str) for e in events)
        filename = f"{self._folder}/{int(time.time() * 1000)}.ndjson"
        try:
            async with self._service_client() as service:
                fs = service.get_file_system_client(self._container)
                file_client = fs.get_file_client(filename)
                await file_client.create_file()
                data = ndjson.encode()
                await file_client.append_data(data, offset=0, length=len(data))
                await file_client.flush_data(len(data))
            log.debug("ADLS Gen2 wrote %d events to %s", len(events), filename)
            return len(events)
        except Exception:
            log.exception("Azure Synapse/ADLS write failed for %d events", len(events))
            return 0
