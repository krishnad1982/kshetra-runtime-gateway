"""Azure Key Vault KMS backend stub."""
from __future__ import annotations

from .base import KMSBackend

_SETUP = """
Azure Key Vault backend is not yet implemented.

To enable it:
1. pip install azure-keyvault-keys azure-identity
2. Set env vars: AZURE_KEYVAULT_URL, AZURE_KEY_NAME
3. Implement encrypt/decrypt using azure.keyvault.keys.KeyClient with RSA-OAEP.
"""


class AzureKeyVaultBackend(KMSBackend):
    def encrypt(self, plaintext: str) -> str:
        raise NotImplementedError(_SETUP)

    def decrypt(self, ciphertext: str) -> str:
        raise NotImplementedError(_SETUP)

    @property
    def key_id(self) -> str:
        raise NotImplementedError(_SETUP)
