"""Kshetra-native Microsoft Agent Framework governance middleware.

Composes the framework-neutral ``GovernanceRunner`` into a MAF ``Agent`` via
native middleware (``AgentMiddleware`` for prompt/response, ``FunctionMiddleware``
for tools) — full Kshetra policy fidelity, not AGT's simpler policy model.

Requires ``agent_framework`` (imported lazily by ``kshetra.compose.middleware``).
"""
from __future__ import annotations

from typing import Any

from agent_framework import AgentMiddleware, FunctionMiddleware

from ..runner import GovernanceRunner


def _messages_text(messages: Any) -> str:
    """Extract the most recent message's text from MAF ``context.messages``."""
    if isinstance(messages, str):
        return messages
    for msg in reversed(list(messages or [])):
        text = getattr(msg, "text", None)
        if text is None:
            text = getattr(msg, "content", None)
        if text:
            return text if isinstance(text, str) else str(text)
    return ""


def _apply_redaction(result: Any, redacted: str) -> None:
    """Best-effort: put redacted text back onto the MAF result object."""
    try:
        result.text = redacted
        return
    except Exception:
        pass
    # Fall back to rewriting the last message's text.
    msgs = getattr(result, "messages", None)
    if msgs:
        try:
            msgs[-1].text = redacted
        except Exception:
            pass


class KshetraMAFAgentMiddleware(AgentMiddleware):
    """Prompt + response governance at the MAF agent boundary."""

    def __init__(self, runner: GovernanceRunner) -> None:
        super().__init__()
        self._runner = runner

    async def process(self, context: Any, call_next: Any) -> None:
        # Prompt surface — raises PermissionError (deny) / ApprovalRequiredError (gate).
        await self._runner.guard_prompt(_messages_text(context.messages))
        # agent_framework passes a zero-arg continuation; the context is closed over.
        await call_next()
        # Response surface — redact in place when policy fires.
        result = getattr(context, "result", None)
        text = getattr(result, "text", None)
        if isinstance(text, str) and text:
            redacted, _ = await self._runner.guard_response(text)
            if redacted != text:
                _apply_redaction(result, redacted)


class KshetraMAFFunctionMiddleware(FunctionMiddleware):
    """Tool governance at the MAF function-invocation boundary."""

    def __init__(self, runner: GovernanceRunner) -> None:
        super().__init__()
        self._runner = runner

    async def process(self, context: Any, call_next: Any) -> None:
        name = getattr(getattr(context, "function", None), "name", "") or ""
        # Tool surface — raises PermissionError on deny.
        await self._runner.guard_tool(name, getattr(context, "arguments", None))
        await call_next()
