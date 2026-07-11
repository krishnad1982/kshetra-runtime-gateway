"""Tests for CRUD on /api/v1/policies (file-based YAML)."""
from __future__ import annotations

import pytest
import yaml


@pytest.fixture
def policy_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("POLICY_PATH", str(tmp_path))
    return tmp_path


@pytest.fixture
def policy_dir_with_file(policy_dir):
    content = {"policies": [{"name": "test-policy", "trigger": "*", "action": "allow"}]}
    (policy_dir / "test-policy.yaml").write_text(yaml.dump(content))
    return policy_dir


def test_list_policies_empty(client, policy_dir):
    resp = client.get("/api/v1/policies")
    assert resp.status_code == 200
    assert resp.json()["policies"] == []


def test_list_policies_returns_files(client, policy_dir_with_file):
    resp = client.get("/api/v1/policies")
    assert resp.status_code == 200
    policies = resp.json()["policies"]
    assert len(policies) == 1
    assert policies[0]["file_id"] == "test-policy"


def test_create_policy(client, policy_dir):
    body = {"id": "new-policy", "content": {"policies": [{"name": "x", "action": "allow"}]}}
    resp = client.post("/api/v1/policies", json=body)
    assert resp.status_code == 201
    assert (policy_dir / "new-policy.yaml").exists()


def test_create_policy_invalid_structure(client, policy_dir):
    body = {"id": "bad", "content": {"not_policies": []}}
    resp = client.post("/api/v1/policies", json=body)
    assert resp.status_code == 422


def test_create_policy_unsafe_id(client, policy_dir):
    body = {"id": "../../etc/passwd", "content": {"policies": []}}
    resp = client.post("/api/v1/policies", json=body)
    assert resp.status_code == 422


def test_create_policy_duplicate_returns_409(client, policy_dir_with_file):
    body = {"id": "test-policy", "content": {"policies": [{"name": "x", "action": "allow"}]}}
    resp = client.post("/api/v1/policies", json=body)
    assert resp.status_code == 409


def test_update_policy(client, policy_dir_with_file):
    body = {"id": "test-policy", "content": {"policies": [{"name": "updated", "action": "deny"}]}}
    resp = client.put("/api/v1/policies/test-policy", json=body)
    assert resp.status_code == 200
    assert resp.json()["updated"] is True


def test_update_nonexistent_returns_404(client, policy_dir):
    body = {"id": "ghost", "content": {"policies": []}}
    resp = client.put("/api/v1/policies/ghost", json=body)
    assert resp.status_code == 404


def test_delete_policy(client, policy_dir_with_file):
    resp = client.delete("/api/v1/policies/test-policy")
    assert resp.status_code == 204
    assert not (policy_dir_with_file / "test-policy.yaml").exists()


def test_delete_nonexistent_returns_404(client, policy_dir):
    resp = client.delete("/api/v1/policies/ghost")
    assert resp.status_code == 404


def test_delete_baseline_is_protected(client, policy_dir):
    (policy_dir / "baseline.yaml").write_text(
        yaml.dump({"policies": [{"name": "b", "action": "allow"}]})
    )
    resp = client.delete("/api/v1/policies/baseline")
    assert resp.status_code == 403


def test_policies_auditor_cannot_write(monkeypatch, client, policy_dir):
    from unittest.mock import patch

    from auth.oidc import CurrentUser

    monkeypatch.setenv("OIDC_ISSUER", "https://fake-issuer")
    fake_user = CurrentUser(sub="a", email=None, name=None, roles=["auditor"])

    async def _fv(token, jwks, issuer, audience):
        return fake_user

    body = {"id": "x", "content": {"policies": [{"name": "x", "action": "allow"}]}}
    with patch("auth.oidc.validate_token", _fv):
        resp = client.post(
            "/api/v1/policies", json=body, headers={"Authorization": "Bearer x"}
        )
    assert resp.status_code == 403
