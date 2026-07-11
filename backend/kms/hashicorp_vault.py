"""HashiCorp Vault Transit backend stub."""
from __future__ import annotations

from .base import KMSBackend

_SETUP = """
HashiCorp Vault Transit backend is not yet implemented.

To enable it:
1. pip install hvac
2. Set env vars: VAULT_ADDR, VAULT_TOKEN, VAULT_TRANSIT_KEY
3. Implement encrypt/decrypt using hvac client transit.encrypt_data / decrypt_data.
"""


class HashiCorpVaultBackend(KMSBackend):
    def encrypt(self, plaintext: str) -> str:
        raise NotImplementedError(_SETUP)

    def decrypt(self, ciphertext: str) -> str:
        raise NotImplementedError(_SETUP)

    @property
    def key_id(self) -> str:
        raise NotImplementedError(_SETUP)
