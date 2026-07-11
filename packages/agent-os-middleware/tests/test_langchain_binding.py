"""Tests for the Kshetra-native LangChain governance middleware."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("langchain.agents.middleware")  # optional framework dep

from kshetra.binding.langchain import KshetraLangChainMiddleware  # noqa: E402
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
        r = GovernanceRunner(agent_id="lc", agent_type="langchain", department="data")
    r._evaluator.evaluate = AsyncMock(return_value=decision)  # type: ignore[attr-defined]
    return r


class _Msg:
    def __init__(self, content: str) -> None:
        self.content = content


class _ToolReq:
    def __init__(self, name: str, args: dict) -> None:
        self.tool_call = {"name": name, "args": args, "id": "1"}


@pytest.mark.asyncio
async def test_before_agent_denies_prompt():
    mw = KshetraLangChainMiddleware(
        _runner_with(DecisionResult(decision=Decision.DENY, policy_name="block", severity="high", alert=True))
    )
    with pytest.raises(PermissionError, match="block"):
        await mw.abefore_agent({"messages": [_Msg("bad prompt")]}, runtime=None)


@pytest.mark.asyncio
async def test_after_agent_redacts_response():
    mw = KshetraLangChainMiddleware(
        _runner_with(DecisionResult(decision=Decision.REDACT, policy_name="redact", severity="high", alert=False))
    )
    msg = _Msg("reach me at a@b.com")
    out = await mw.aafter_agent({"messages": [msg]}, runtime=None)
    assert "[REDACTED]" in msg.content
    assert out == {"messages": [msg]}


@pytest.mark.asyncio
async def test_wrap_tool_call_denies_blocked_tool():
    mw = KshetraLangChainMiddleware(
        _runner_with(DecisionResult(decision=Decision.DENY, policy_name="block-tool", severity="high", alert=True))
    )
    handler = AsyncMock()
    with pytest.raises(PermissionError, match="send_email"):
        await mw.awrap_tool_call(_ToolReq("send_email", {"to": "x@y.com"}), handler)
    handler.assert_not_called()


@pytest.mark.asyncio
async def test_wrap_tool_call_allows_and_delegates():
    mw = KshetraLangChainMiddleware(
        _runner_with(DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False))
    )
    handler = AsyncMock(return_value="tool-result")
    req = _ToolReq("get_weather", {"city": "paris"})
    result = await mw.awrap_tool_call(req, handler)
    assert result == "tool-result"
    handler.assert_awaited_once_with(req)
