"""AWS KMS backend stub."""
from __future__ import annotations

from .base import KMSBackend

_SETUP = """
AWS KMS backend is not yet implemented.

To enable it:
1. pip install boto3
2. Set env vars: AWS_KMS_KEY_ID, AWS_DEFAULT_REGION (+ standard AWS credentials)
3. Implement encrypt/decrypt using boto3 kms client with GenerateDataKey / Decrypt.
"""


class AWSKMSBackend(KMSBackend):
    def encrypt(self, plaintext: str) -> str:
        raise NotImplementedError(_SETUP)

    def decrypt(self, ciphertext: str) -> str:
        raise NotImplementedError(_SETUP)

    @property
    def key_id(self) -> str:
        raise NotImplementedError(_SETUP)
