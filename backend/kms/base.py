"""Abstract KMS backend interface."""
from __future__ import annotations

from abc import ABC, abstractmethod


class KMSBackend(ABC):
    """Pluggable key-management backend for encrypting audit event payloads."""

    @abstractmethod
    def encrypt(self, plaintext: str) -> str:
        """Return an opaque ciphertext string for the given plaintext."""

    @abstractmethod
    def decrypt(self, ciphertext: str) -> str:
        """Recover the original plaintext from a ciphertext produced by encrypt()."""

    @property
    @abstractmethod
    def key_id(self) -> str:
        """Human-readable identifier for the active key (for audit purposes)."""
