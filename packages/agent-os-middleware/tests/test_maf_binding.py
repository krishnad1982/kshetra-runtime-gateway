"""Tests for the Kshetra-native MAF governance middleware."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("agent_framework")  # optional framework dep

from kshetra.binding.maf import (  # noqa: E402
    KshetraMAFAgentMiddleware,
    KshetraMAFFunctionMiddleware,
)
from kshetra.decision import Decision, DecisionResult  # noqa: E402
from kshetra.runner import GovernanceRunner  # noqa: E402


def _mock_queue() -> AsyncMock:
    q = AsyncMock()
    q.start = AsyncMock()
    q.enqueue = AsyncMock()
    return q


def _runner_with(decision: DecisionResult) -> GovernanceRunner:
    with patch("kshetra.runner.build_queue", return_value=_mock_queue()), \
         patch("kshetra.runner._discover_policy_packages", return_value=[]):
        r = GovernanceRunner(agent_id="maf", agent_type="maf", department="data")
    r._evaluator.evaluate = AsyncMock(return_value=decision)  # type: ignore[attr-defined]
    return r


class _Msg:
    def __init__(self, text: str) -> None:
        self.text = text


class _Result:
    def __init__(self, text: str) -> None:
        self.text = text


class _AgentCtx:
    def __init__(self, prompt: str, response: str) -> None:
        self.messages = [_Msg(prompt)]
        self.result = _Result(response)


class _Fn:
    def __init__(self, name: str) -> None:
        self.name = name


class _FnCtx:
    def __init__(self, name: str, args: dict) -> None:
        self.function = _Fn(name)
        self.arguments = args
        self.result = None


@pytest.mark.asyncio
async def test_maf_agent_middleware_denies_prompt():
    mw = KshetraMAFAgentMiddleware(
        _runner_with(DecisionResult(decision=Decision.DENY, policy_name="block", severity="high", alert=True))
    )
    call_next = AsyncMock()
    with pytest.raises(PermissionError, match="block"):
        await mw.process(_AgentCtx("bad", ""), call_next)
    call_next.assert_not_awaited()


@pytest.mark.asyncio
async def test_maf_agent_middleware_redacts_response():
    mw = KshetraMAFAgentMiddleware(
        _runner_with(DecisionResult(decision=Decision.REDACT, policy_name="redact", severity="high", alert=False))
    )
    ctx = _AgentCtx("hi", "mail me at a@b.com")
    call_next = AsyncMock()
    await mw.process(ctx, call_next)
    call_next.assert_awaited_once_with()  # zero-arg continuation (agent_framework convention)
    assert "[REDACTED]" in ctx.result.text


@pytest.mark.asyncio
async def test_maf_function_middleware_denies_tool():
    mw = KshetraMAFFunctionMiddleware(
        _runner_with(DecisionResult(decision=Decision.DENY, policy_name="block-tool", severity="high", alert=True))
    )
    call_next = AsyncMock()
    with pytest.raises(PermissionError, match="send_email"):
        await mw.process(_FnCtx("send_email", {"to": "x"}), call_next)
    call_next.assert_not_awaited()


@pytest.mark.asyncio
async def test_maf_function_middleware_allows_tool():
    mw = KshetraMAFFunctionMiddleware(
        _runner_with(DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False))
    )
    call_next = AsyncMock()
    await mw.process(_FnCtx("get_weather", {"city": "paris"}), call_next)
    call_next.assert_awaited_once_with()  # zero-arg continuation (agent_framework convention)
