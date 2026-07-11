"""Tests for the Kshetra-native Google ADK governance plugin."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("google.adk.plugins.base_plugin")  # optional framework dep

from kshetra.binding.adk import KshetraADKPlugin  # noqa: E402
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
        r = GovernanceRunner(agent_id="adk", agent_type="google_adk", department="data")
    r._evaluator.evaluate = AsyncMock(return_value=decision)  # type: ignore[attr-defined]
    return r


def _content(text: str):
    from google.genai import types
    return types.Content(role="user", parts=[types.Part(text=text)])


class _Session:
    def __init__(self, events: list) -> None:
        self.events = events


class _Event:
    def __init__(self, content) -> None:
        self.content = content


class _CallbackCtx:
    def __init__(self, prompt: str, response: str) -> None:
        self.user_content = _content(prompt)
        self.session = _Session([_Event(_content(response))])


class _Tool:
    def __init__(self, name: str) -> None:
        self.name = name


@pytest.mark.asyncio
async def test_before_agent_callback_denies_prompt():
    plugin = KshetraADKPlugin(
        _runner_with(DecisionResult(decision=Decision.DENY, policy_name="block", severity="high", alert=True))
    )
    with pytest.raises(PermissionError, match="block"):
        await plugin.before_agent_callback(agent=None, callback_context=_CallbackCtx("bad", ""))


@pytest.mark.asyncio
async def test_before_agent_callback_allows_and_extracts_real_prompt_text():
    runner = _runner_with(DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False))
    plugin = KshetraADKPlugin(runner)
    ctx = _CallbackCtx("best places in paris", "")
    result = await plugin.before_agent_callback(agent=None, callback_context=ctx)
    assert result is None
    # Assert the real prompt text (not a synthetic placeholder) reached the evaluator.
    call_action = runner._evaluator.evaluate.call_args[0][0]
    assert call_action["payload"] == "best places in paris"


@pytest.mark.asyncio
async def test_after_agent_callback_redacts_last_session_event_text():
    plugin = KshetraADKPlugin(
        _runner_with(DecisionResult(decision=Decision.REDACT, policy_name="redact", severity="high", alert=False))
    )
    ctx = _CallbackCtx("hi", "reach me at a@b.com")
    result = await plugin.after_agent_callback(agent=None, callback_context=ctx)
    assert result is not None
    assert "[REDACTED]" in result.parts[0].text


@pytest.mark.asyncio
async def test_after_agent_callback_returns_none_when_allowed():
    plugin = KshetraADKPlugin(
        _runner_with(DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False))
    )
    ctx = _CallbackCtx("hi", "Paris has great museums.")
    result = await plugin.after_agent_callback(agent=None, callback_context=ctx)
    assert result is None


@pytest.mark.asyncio
async def test_before_tool_callback_denies_blocked_tool():
    plugin = KshetraADKPlugin(
        _runner_with(DecisionResult(decision=Decision.DENY, policy_name="block-tool", severity="high", alert=True))
    )
    with pytest.raises(PermissionError, match="send_email"):
        await plugin.before_tool_callback(tool=_Tool("send_email"), tool_args={"to": "x"}, tool_context=None)


@pytest.mark.asyncio
async def test_before_tool_callback_allows_permitted_tool():
    plugin = KshetraADKPlugin(
        _runner_with(DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False))
    )
    result = await plugin.before_tool_callback(
        tool=_Tool("get_weather"), tool_args={"city": "paris"}, tool_context=None
    )
    assert result is None
