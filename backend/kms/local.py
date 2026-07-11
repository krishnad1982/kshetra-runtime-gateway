"""Local Fernet-based KMS backend for development and single-node deployments."""
from __future__ import annotations

import logging
import os

from cryptography.fernet import Fernet

from .base import KMSBackend

log = logging.getLogger(__name__)

_ENV_KEY = "KMS_LOCAL_KEY"


class LocalKMSBackend(KMSBackend):
    """Symmetric AES-128-CBC encryption using Fernet.

    Reads the base-64 Fernet key from KMS_LOCAL_KEY env var.  If the var is
    unset a fresh key is generated at startup — NOT suitable for production
    because the key is lost on restart (existing ciphertexts become
    unreadable).  Set KMS_LOCAL_KEY to a stable value in production:

        python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    """

    def __init__(self) -> None:
        raw = os.getenv(_ENV_KEY, "")
        if raw:
            key = raw.encode()
        else:
            key = Fernet.generate_key()
            log.warning(
                "KMS_LOCAL_KEY is not set — generated a transient Fernet key. "
                "Ciphertexts will be unreadable after restart."
            )
        self._fernet = Fernet(key)
        self._key_id = "local:" + key[:8].decode(errors="replace")

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, ciphertext: str) -> str:
        return self._fernet.decrypt(ciphertext.encode()).decode()

    @property
    def key_id(self) -> str:
        return self._key_id
