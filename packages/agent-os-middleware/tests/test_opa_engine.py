"""Tests for OPA Rego engine."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from kshetra.decision import Decision
from kshetra.engines.opa import OpaEngine

ACTION = {"agent_id": "a1", "action_type": "tool_call", "tool": "bash"}


def _make_proc(stdout: bytes, returncode: int = 0) -> MagicMock:
    proc = MagicMock()
    proc.returncode = returncode
    proc.communicate = AsyncMock(return_value=(stdout, b""))
    return proc


@pytest.mark.asyncio
async def test_unavailable_returns_allow():
    with patch("shutil.which", return_value=None):
        engine = OpaEngine()
    assert not engine.available
    result = await engine.evaluate("/some/policy.rego", ACTION)
    assert result.decision == Decision.ALLOW


@pytest.mark.asyncio
async def test_evaluate_deny():
    payload = json.dumps({
        "result": [{"expressions": [{"value": {
            "decision": "deny",
            "severity": "high",
            "alert": True,
            "policy_name": "no-bash",
        }}]}]
    }).encode()
    proc = _make_proc(payload)
    with patch("shutil.which", return_value="/usr/bin/opa"):
        engine = OpaEngine()
    with patch("asyncio.create_subprocess_exec", new_callable=AsyncMock, return_value=proc):
        result = await engine.evaluate("/p.rego", ACTION)
    assert result.decision == Decision.DENY
    assert result.severity == "high"
    assert result.alert is True
    assert result.policy_name == "no-bash"


@pytest.mark.asyncio
async def test_evaluate_allow():
    payload = json.dumps({
        "result": [{"expressions": [{"value": {"decision": "allow", "severity": "low", "alert": False}}]}]
    }).encode()
    proc = _make_proc(payload)
    with patch("shutil.which", return_value="/usr/bin/opa"):
        engine = OpaEngine()
    with patch("asyncio.create_subprocess_exec", new_callable=AsyncMock, return_value=proc):
        result = await engine.evaluate("/p.rego", ACTION)
    assert result.decision == Decision.ALLOW


@pytest.mark.asyncio
async def test_timeout_returns_allow():
    with patch("shutil.which", return_value="/usr/bin/opa"):
        engine = OpaEngine()
    proc = MagicMock()
    proc.communicate = AsyncMock(side_effect=TimeoutError())
    with patch("asyncio.create_subprocess_exec", new_callable=AsyncMock, return_value=proc):
        with patch("asyncio.wait_for", side_effect=TimeoutError()):
            result = await engine.evaluate("/p.rego", ACTION)
    assert result.decision == Decision.ALLOW


@pytest.mark.asyncio
async def test_bad_json_returns_allow():
    proc = _make_proc(b"not json at all")
    with patch("shutil.which", return_value="/usr/bin/opa"):
        engine = OpaEngine()
    with patch("asyncio.create_subprocess_exec", new_callable=AsyncMock, return_value=proc):
        result = await engine.evaluate("/p.rego", ACTION)
    assert result.decision == Decision.ALLOW
