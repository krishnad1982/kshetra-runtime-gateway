"""Tests for Cedar policy engine."""
from __future__ import annotations

import sys
import types
from unittest.mock import patch

import pytest
from kshetra.decision import Decision

ACTION = {"agent_id": "a1", "action_type": "tool_call", "tool": "bash"}


def _make_cedar_module(decision_value: str) -> types.ModuleType:
    """Build a fake cedar_policy module with the given authorization decision."""
    cedar = types.ModuleType("cedar_policy")

    class _Decision:
        Allow = "Allow"
        Deny = "Deny"

    cedar.Decision = _Decision  # type: ignore[attr-defined]

    class _EntityUID:
        @staticmethod
        def from_str(s: str) -> _EntityUID:
            return _EntityUID()

    cedar.EntityUID = _EntityUID  # type: ignore[attr-defined]

    class _Context:
        @staticmethod
        def from_dict(d: dict) -> _Context:
            return _Context()

    cedar.Context = _Context  # type: ignore[attr-defined]

    class _Entities:
        pass

    cedar.Entities = _Entities  # type: ignore[attr-defined]

    class _Response:
        def __init__(self, decision: str) -> None:
            self.decision = decision

    class _Authorizer:
        def is_authorized(self, request: object, policy_set: object, entities: object) -> _Response:
            return _Response(decision_value)

    cedar.Authorizer = _Authorizer  # type: ignore[attr-defined]

    class _PolicySet:
        def __init__(self, text: str) -> None:
            pass

    cedar.PolicySet = _PolicySet  # type: ignore[attr-defined]

    class _Request:
        def __init__(self, **kwargs: object) -> None:
            pass

    cedar.Request = _Request  # type: ignore[attr-defined]

    return cedar


@pytest.mark.asyncio
async def test_unavailable_returns_allow():
    """When cedar_policy is not installed, evaluate() must return ALLOW."""
    import importlib.util
    with patch.object(importlib.util, "find_spec", return_value=None):
        # Re-import with find_spec returning None
        import importlib

        import kshetra.engines.cedar as cedar_mod
        importlib.reload(cedar_mod)
        engine = cedar_mod.CedarEngine()
        result = await engine.evaluate("permit(principal, action, resource);", ACTION)
    assert result.decision == Decision.ALLOW
    # Restore module
    importlib.reload(cedar_mod)


@pytest.mark.asyncio
async def test_authorize_deny():
    """Cedar Deny response maps to Decision.DENY."""
    fake_cedar = _make_cedar_module("Deny")
    with patch.dict(sys.modules, {"cedar_policy": fake_cedar}):
        import kshetra.engines.cedar as cedar_mod
        # Patch _CEDAR_AVAILABLE for this test
        with patch.object(cedar_mod, "_CEDAR_AVAILABLE", True):
            engine = cedar_mod.CedarEngine()
            result = await engine.evaluate("forbid(principal, action, resource);", ACTION)
    assert result.decision == Decision.DENY
    assert result.alert is True


@pytest.mark.asyncio
async def test_authorize_allow():
    """Cedar Allow response maps to Decision.ALLOW."""
    fake_cedar = _make_cedar_module("Allow")
    with patch.dict(sys.modules, {"cedar_policy": fake_cedar}):
        import kshetra.engines.cedar as cedar_mod
        with patch.object(cedar_mod, "_CEDAR_AVAILABLE", True):
            engine = cedar_mod.CedarEngine()
            result = await engine.evaluate("permit(principal, action, resource);", ACTION)
    assert result.decision == Decision.ALLOW
    assert result.alert is False
