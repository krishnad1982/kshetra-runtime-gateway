"""Pluggable KMS backends for encrypted audit payload storage."""
from __future__ import annotations

import logging
import os

from .aws_kms import AWSKMSBackend
from .azure_keyvault import AzureKeyVaultBackend
from .base import KMSBackend
from .hashicorp_vault import HashiCorpVaultBackend
from .local import LocalKMSBackend

__all__ = [
    "KMSBackend",
    "LocalKMSBackend",
    "AzureKeyVaultBackend",
    "AWSKMSBackend",
    "HashiCorpVaultBackend",
    "get_kms_backend",
]

log = logging.getLogger(__name__)

_PROVIDERS: dict[str, type[KMSBackend]] = {
    "local": LocalKMSBackend,
    "azure": AzureKeyVaultBackend,
    "aws": AWSKMSBackend,
    "vault": HashiCorpVaultBackend,
}


def _platform_kms_provider() -> str:
    import json
    from pathlib import Path
    path = Path(os.getenv("KSHETRA_CONFIG_PATH", "./config/kshetra.json"))
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data.get("kms", {}).get("provider", "")
        except Exception:
            pass
    return ""


# Map admin-config provider names to the KMS provider keys
_PROVIDER_ALIASES = {
    "azure_keyvault": "azure",
    "aws_kms": "aws",
    "hashicorp_vault": "vault",
}


def get_kms_backend() -> KMSBackend | None:
    """Return a configured KMS backend.

    Priority: KMS_PROVIDER env var > admin config file > no encryption (None).
    Provider names: local | azure | azure_keyvault | aws | aws_kms | vault | hashicorp_vault
    """
    raw = (os.getenv("KMS_PROVIDER") or _platform_kms_provider()).strip().lower()
    provider = _PROVIDER_ALIASES.get(raw, raw)
    if not provider or provider == "local" and not os.getenv("KMS_PROVIDER"):
        # 'local' from config file only makes sense when a key is actually configured
        pass
    if not provider:
        return None
    cls = _PROVIDERS.get(provider)
    if cls is None:
        log.error("Unknown KMS_PROVIDER %r — must be one of %s", provider, list(_PROVIDERS))
        return None
    log.info("KMS provider: %s", provider)
    return cls()
