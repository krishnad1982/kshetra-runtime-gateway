"""Tests that MAFGovernanceMiddleware and KshetraGateway wire audit emission correctly."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

# Ensure audit-logger is importable
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "packages"))

from audit_logger import AuditEmitter
from kshetra.decision import Decision
from kshetra.gateway import KshetraGateway
from kshetra.legacy_middleware import MAFGovernanceMiddleware


class _StubAgent:
    async def run(self, *a, **kw):
        return {}


@pytest.fixture
def policy_dir(tmp_path):
    (tmp_path / "p.yaml").write_text(
        "policies:\n"
        "  - name: block-dangerous\n"
        "    trigger: tool_call\n"
        "    condition:\n"
        "      tool: dangerous_tool\n"
        "    action: deny\n"
        "    severity: high\n"
    )
    return str(tmp_path)


@pytest.fixture
def mock_emitter():
    e = AsyncMock(spec=AuditEmitter)
    return e


@pytest.fixture
def middleware(policy_dir, mock_emitter):
    return MAFGovernanceMiddleware(
        agent=_StubAgent(),
        policy_path=policy_dir,
        audit_emitter=mock_emitter,
    )


async def test_emit_called_on_allow(middleware, mock_emitter):
    await middleware.execute_action({"type": "tool_call", "tool": "safe_tool"})
    mock_emitter.emit.assert_called_once()
    event = mock_emitter.emit.call_args[0][0]
    assert event.decision == Decision.ALLOW.value
    assert event.action_type == "tool_call"


async def test_emit_called_on_deny(middleware, mock_emitter):
    with pytest.raises(PermissionError):
        await middleware.execute_action({"type": "tool_call", "tool": "dangerous_tool"})
    mock_emitter.emit.assert_called_once()
    event = mock_emitter.emit.call_args[0][0]
    assert event.decision == Decision.DENY.value
    assert event.policy_matched == "block-dangerous"
    assert event.severity == "high"


async def test_emit_skipped_when_no_emitter(policy_dir):
    mw = MAFGovernanceMiddleware(agent=_StubAgent(), policy_path=policy_dir)
    result = await mw.execute_action({"type": "tool_call", "tool": "safe_tool"})
    assert "latency_ms" in result   # normal path completed


async def test_emit_degraded_on_unexpected_exception(policy_dir, mock_emitter):
    mw = MAFGovernanceMiddleware(
        agent=_StubAgent(),
        policy_path=policy_dir,
        fail_open=True,
        audit_emitter=mock_emitter,
    )
    with patch.object(mw._interceptor, "intercept", side_effect=RuntimeError("boom")):
        result = await mw.execute_action({"type": "tool_call", "tool": "x"})
    assert result.get("degraded") is True
    mock_emitter.emit.assert_called_once()
    event = mock_emitter.emit.call_args[0][0]
    assert event.metadata.get("degraded") is True


async def test_gateway_passes_emitter_to_middleware(policy_dir):
    mock_redis = AsyncMock()
    mock_redis.xadd = AsyncMock(return_value=b"1-0")

    gateway = KshetraGateway(policy_path=policy_dir, redis_client=mock_redis)
    wrapped = gateway.wrap(_StubAgent())

    assert wrapped._audit_emitter is not None
    assert isinstance(wrapped._audit_emitter, AuditEmitter)
    assert wrapped._audit_emitter is gateway._audit_emitter
