"""Kshetra-native Google ADK governance plugin.

Composes the framework-neutral ``GovernanceRunner`` into a Google ADK
``Runner`` via native ``BasePlugin`` hooks — full Kshetra policy fidelity
(prompt deny, response redaction, tool allow+deny, approval gate, events),
not AGT's kernel (which routes through AGT's own "v5 ACS" bridge — a separate,
optional ``agt`` package that is not installed by default and raises at the
first real callback if missing).

Verified against ``google-adk==2.4.0``'s real ``BasePlugin`` ABC (do not assume
AGT's own ``GovernancePlugin`` signatures/attributes match — they don't:
``after_tool_callback``'s real parameter is ``result``, not ``tool_result``):

- Prompt text: ``callback_context.user_content`` (a ``types.Content`` with
  ``.parts[].text``).
- Response text: **not** ``callback_context.output`` (empty for a plain
  ``LlmAgent`` at ``after_agent_callback`` time) — the real text is the last
  session event's content: ``callback_context.session.events[-1].content``.
- Redaction limitation: returning a replacement ``types.Content`` from
  ``after_agent_callback`` **appends** a new event; it does not remove/replace
  the original unredacted event from session history. Treat ADK redaction as
  best-effort (the *last* event a caller reads is redacted) rather than a true
  scrub, until ADK exposes in-place event mutation.

**Exception-wrapping caveat (verified against a live `InMemoryRunner` run):**
ADK's ``PluginManager._run_callbacks`` catches *any* exception raised inside a
plugin callback and re-raises it as ``RuntimeError(...) from original`` — so a
policy DENY still stops the agent (the model is never called), but callers see
a ``RuntimeError`` wrapping the ``PermissionError``/``ApprovalRequiredError``,
not the original exception type directly (unlike the MAF/LangChain bindings,
where those propagate unwrapped). To distinguish a governance deny from a
genuine runtime error, catch ``RuntimeError`` and inspect ``e.__cause__``.

Requires ``google-adk`` (imported lazily by ``kshetra.compose.plugin``).
"""
from __future__ import annotations

from typing import Any

from google.adk.plugins.base_plugin import BasePlugin
from google.genai import types

from ..runner import GovernanceRunner


def _content_text(content: Any) -> str:
    """Best-effort extraction of text from a google.genai types.Content."""
    parts = getattr(content, "parts", None) or []
    return "".join(getattr(p, "text", "") or "" for p in parts)


class KshetraADKPlugin(BasePlugin):
    """Runs Kshetra governance at the ADK Runner's native plugin hooks."""

    def __init__(self, runner: GovernanceRunner, name: str = "governance") -> None:
        super().__init__(name=name)
        self._runner = runner

    async def before_agent_callback(
        self, *, agent: Any, callback_context: Any
    ) -> types.Content | None:
        # Prompt surface — raises PermissionError (deny) / ApprovalRequiredError (gate).
        prompt = _content_text(getattr(callback_context, "user_content", None))
        await self._runner.guard_prompt(prompt)
        return None

    async def after_agent_callback(
        self, *, agent: Any, callback_context: Any
    ) -> types.Content | None:
        # Response surface — the real text lives in the last session event,
        # not callback_context.output (empty for a plain LlmAgent here).
        events = getattr(getattr(callback_context, "session", None), "events", None) or []
        if not events:
            return None
        text = _content_text(getattr(events[-1], "content", None))
        if not text:
            return None
        redacted, _ = await self._runner.guard_response(text)
        if redacted == text:
            return None
        # Best-effort: appends a redacted follow-up event (see module docstring —
        # ADK does not support replacing a completed event's content in place).
        return types.Content(role="model", parts=[types.Part(text=redacted)])

    async def before_tool_callback(
        self, *, tool: Any, tool_args: dict[str, Any], tool_context: Any
    ) -> dict[str, Any] | None:
        # Tool surface — raises PermissionError on deny.
        await self._runner.guard_tool(getattr(tool, "name", "unknown"), tool_args)
        return None
