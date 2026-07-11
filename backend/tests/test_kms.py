"""Tests for pluggable KMS backends."""
from __future__ import annotations

import pytest


def test_local_backend_round_trip():
    from kms import LocalKMSBackend
    backend = LocalKMSBackend()
    plaintext = '{"agent_id": "test", "action": "read_file"}'
    ciphertext = backend.encrypt(plaintext)
    assert ciphertext != plaintext
    assert backend.decrypt(ciphertext) == plaintext


def test_local_backend_different_ciphertexts():
    from kms import LocalKMSBackend
    backend = LocalKMSBackend()
    plaintext = "same input"
    c1 = backend.encrypt(plaintext)
    c2 = backend.encrypt(plaintext)
    # Fernet uses a random IV so ciphertexts differ even for identical inputs
    assert c1 != c2
    assert backend.decrypt(c1) == plaintext
    assert backend.decrypt(c2) == plaintext


def test_local_backend_key_id_format():
    from kms import LocalKMSBackend
    backend = LocalKMSBackend()
    assert backend.key_id.startswith("local:")


def test_azure_stub_raises_not_implemented():
    from kms import AzureKeyVaultBackend
    b = AzureKeyVaultBackend()
    with pytest.raises(NotImplementedError):
        b.encrypt("x")
    with pytest.raises(NotImplementedError):
        b.decrypt("x")


def test_aws_stub_raises_not_implemented():
    from kms import AWSKMSBackend
    b = AWSKMSBackend()
    with pytest.raises(NotImplementedError):
        b.encrypt("x")


def test_vault_stub_raises_not_implemented():
    from kms import HashiCorpVaultBackend
    b = HashiCorpVaultBackend()
    with pytest.raises(NotImplementedError):
        b.encrypt("x")


def test_get_kms_backend_returns_none_when_unset(monkeypatch):
    monkeypatch.delenv("KMS_PROVIDER", raising=False)
    from kms import get_kms_backend
    assert get_kms_backend() is None


def test_get_kms_backend_returns_local(monkeypatch):
    monkeypatch.setenv("KMS_PROVIDER", "local")
    from kms import LocalKMSBackend, get_kms_backend
    backend = get_kms_backend()
    assert isinstance(backend, LocalKMSBackend)
