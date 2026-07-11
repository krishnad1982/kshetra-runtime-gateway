"""Kshetra-native LangChain governance middleware.

Composes the framework-neutral ``GovernanceRunner`` into a LangChain/LangGraph
``create_agent`` via native ``AgentMiddleware`` hooks — full Kshetra policy
fidelity (prompt deny, response redaction, tool allow+deny, approval gate,
events), not AGT's simpler policy model.

**Invoke the governed agent asynchronously — ``await agent.ainvoke(...)``** (or
``astream``). Only the async hooks (``abefore_agent`` / ``aafter_agent`` /
``awrap_tool_call``) are implemented, because ``GovernanceRunner`` is async
(async policy eval + async audit queue). Calling the sync ``agent.invoke(...)``
raises a clear LangChain error ("No synchronous function provided … invoke via
the async API").

Requires ``langchain`` (imported lazily by ``kshetra.compose.middleware``).
"""
from __future__ import annotations

from typing import Any

from langchain.agents.middleware import AgentMiddleware

from ..runner import GovernanceRunner


def _last_text(messages: Any) -> str:
    """Best-effort extraction of the most recent message's text content."""
    for msg in reversed(list(messages or [])):
        content = getattr(msg, "content", None)
        if content is None and isinstance(msg, dict):
            content = msg.get("content")
        if content:
            return content if isinstance(content, str) else str(content)
    return ""


class KshetraLangChainMiddleware(AgentMiddleware):
    """Runs Kshetra governance at the LangChain agent's native lifecycle hooks."""

    def __init__(self, runner: GovernanceRunner) -> None:
        super().__init__()
        self._runner = runner

    async def abefore_agent(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        # Prompt surface — raises PermissionError (deny) / ApprovalRequiredError (gate).
        await self._runner.guard_prompt(_last_text(state.get("messages")))
        return None

    async def aafter_agent(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        # Response surface — redact the final message in place when policy fires.
        messages = state.get("messages") or []
        if not messages:
            return None
        last = messages[-1]
        text = getattr(last, "content", None)
        if not isinstance(text, str) or not text:
            return None
        redacted, _ = await self._runner.guard_response(text)
        if redacted != text:
            try:
                last.content = redacted
            except Exception:
                return None
            return {"messages": messages}
        return None

    async def awrap_tool_call(self, request: Any, handler: Any) -> Any:
        # Tool surface — raises PermissionError on deny; else delegates.
        tool_call = getattr(request, "tool_call", {}) or {}
        name = tool_call.get("name", "") if isinstance(tool_call, dict) else getattr(tool_call, "name", "")
        args = tool_call.get("args") if isinstance(tool_call, dict) else getattr(tool_call, "args", None)
        await self._runner.guard_tool(name, args)
        return await handler(request)
