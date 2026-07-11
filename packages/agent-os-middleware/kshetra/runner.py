"""GovernanceRunner — framework-neutral governance core.

Runs the Kshetra ``PolicyEvaluator`` at the prompt / response / tool surfaces,
applies response redaction, raises ``PermissionError`` (deny) or
``ApprovalRequiredError`` (gate), and emits audit events to ``KshetraEventSink``.

This is the reusable core that per-framework governance middleware composes into
an agent at construction. It never retrofits a built agent and knows nothing
about any specific framework — callers translate their framework's lifecycle
hooks into ``guard_prompt`` / ``guard_response`` / ``guard_tool`` calls.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from agent_os import GovernanceEvent, GovernanceEventKind

from ._helpers import _OTEL_TRACER, _discover_policy_packages, _discover_policy_version
from .config import (
    resolve_agent_id,
    resolve_department,
    resolve_dsn,
    resolve_gate_approvals,
    resolve_policy,
)
from .decision import ApprovalRequiredError, Decision, DecisionResult
from .evaluator import PolicyEvaluator
from .sink import KshetraEventSink
from .wal import build_queue

log = logging.getLogger(__name__)

# Response-tier redaction patterns (email, phone) applied on Decision.REDACT.
_REDACTION_PATTERNS = [
    r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
    r"\b(\+\d{1,3}[- ]?)?\(?\d{3}\)?[- ]?\d{3}[- ]?\d{4}\b",
]


class GovernanceRunner:
    """Framework-neutral policy gate + audit emitter, shared by all bindings."""

    def __init__(
        self,
        *,
        agent_id: str | None = None,
        agent_type: str = "custom",
        department: str | None = None,
        policy: str | list[str] | None = None,
        fail_open: bool = True,
        gate_approvals: bool | None = None,
    ) -> None:
        # Apply global config + env defaults (explicit > env > configure() > default).
        self.agent_id = resolve_agent_id(agent_id)
        self.agent_type = agent_type
        self.department = resolve_department(department)
        self.gate_approvals = resolve_gate_approvals(gate_approvals)
        self.policy_version = _discover_policy_version()

        resolved_policy = resolve_policy(policy)
        # policy=[org, dept, agent] (1-3 entries) — positional tiers, no implicit
        # CWD fallback. A single str/None behaves exactly as the org-only tier.
        if isinstance(resolved_policy, list):
            org_policy = resolved_policy[0] if len(resolved_policy) > 0 else None
            dept_policy = resolved_policy[1] if len(resolved_policy) > 1 else None
            agent_policy = resolved_policy[2] if len(resolved_policy) > 2 else None
        else:
            org_policy, dept_policy, agent_policy = resolved_policy, None, None

        paths = _discover_policy_packages(org_policy)
        self._evaluator = PolicyEvaluator(
            paths,
            fail_open=fail_open,
            department_policy_path=dept_policy,
            department=self.department,
            agent_policy_path=agent_policy,
            agent_id=self.agent_id,
        )
        self._queue = build_queue(resolve_dsn(None))
        self._sink: KshetraEventSink | None = None
        self._started = False

    # ── lifecycle ─────────────────────────────────────────────────────────────

    async def _ensure_started(self) -> None:
        if self._started:
            return
        await self._queue.start()
        self._sink = KshetraEventSink(
            self._queue,
            department=self.department,
            policy_version=self.policy_version,
            loop=asyncio.get_running_loop(),
        )
        self._started = True

    async def aclose(self) -> None:
        """Drain + stop the audit queue while the loop is alive."""
        if not self._started:
            return
        try:
            await self._queue.drain()
        finally:
            await self._queue.stop()

    # ── surfaces ────────────────────────────────────────────────────────────────

    async def guard_prompt(self, prompt: str, *, skip_approval_gate: bool = False) -> DecisionResult:
        """Evaluate the prompt surface. Emits an event; raises on deny/gate."""
        await self._ensure_started()
        t0 = time.perf_counter()
        result = await self._evaluate(self._action("prompt", prompt))
        latency = (time.perf_counter() - t0) * 1000

        if result.decision == Decision.DENY:
            self._emit(result, latency, prompt)
            raise PermissionError(
                f"Kshetra blocked this request — policy: '{result.policy_name}'"
            )
        if (
            result.decision == Decision.REQUIRE_APPROVAL
            and self.gate_approvals
            and not skip_approval_gate
        ):
            event_id = str(uuid.uuid4())
            self._emit(result, latency, prompt, event_id=event_id)
            raise ApprovalRequiredError(
                f"This request requires human approval before it can proceed — "
                f"policy: '{result.policy_name}'. "
                f"Check the Approvals inbox or poll GET /api/v1/approvals/{event_id}",
                policy_name=result.policy_name,
                event_id=event_id,
            )
        self._emit(result, latency, prompt)
        return result

    async def guard_response(self, text: str) -> tuple[str, DecisionResult | None]:
        """Evaluate the response surface. Returns (possibly-redacted text, result)."""
        if not text:
            return text, None
        await self._ensure_started()
        t0 = time.perf_counter()
        action = self._action("response", text)
        result = await self._evaluate(action)
        latency = (time.perf_counter() - t0) * 1000

        out = text
        if result.decision == Decision.REDACT:
            for pattern in _REDACTION_PATTERNS:
                out = re.sub(pattern, "[REDACTED]", out)
        self._emit(result, latency, text)
        return out, result

    async def guard_tool(self, tool_name: str, args: Any = None) -> DecisionResult:
        """Evaluate the tool surface. Emits an event; raises on deny."""
        await self._ensure_started()
        t0 = time.perf_counter()
        action = self._action("tool", str(args if args is not None else ""), tool=tool_name)
        result = await self._evaluate(action)
        latency = (time.perf_counter() - t0) * 1000
        self._emit(result, latency, tool_name)
        if result.decision == Decision.DENY:
            raise PermissionError(
                f"Kshetra blocked tool '{tool_name}' — policy: '{result.policy_name}'"
            )
        return result

    # ── internals ─────────────────────────────────────────────────────────────

    def _action(self, surface: str, payload: str, tool: str = "chat_completion") -> dict[str, Any]:
        return {
            "type": surface,
            "action_type": surface,
            "agent_id": self.agent_id,
            "agent_type": self.agent_type,
            "department": self.department,
            "tool": tool,
            "payload": payload,
        }

    async def _evaluate(self, action: dict[str, Any]) -> DecisionResult:
        if _OTEL_TRACER is None:
            return await self._evaluator.evaluate(action)
        with _OTEL_TRACER.start_as_current_span("kshetra.governance.evaluate") as span:
            result = await self._evaluator.evaluate(action)
            span.set_attribute("agent.id", action.get("agent_id", ""))
            span.set_attribute("agent.department", action.get("department", ""))
            span.set_attribute("agent.type", action.get("agent_type", ""))
            span.set_attribute("governance.decision", str(result.decision))
            span.set_attribute("policy.matched", result.policy_name or "")
            span.set_attribute("governance.severity", result.severity)
            span.set_attribute("governance.alert", result.alert)
            return result

    def _emit(
        self,
        result: DecisionResult,
        latency_ms: float,
        payload: str,
        *,
        event_id: str | None = None,
    ) -> None:
        if self._sink is None:
            return
        kind = (
            GovernanceEventKind.POLICY_VIOLATION
            if result.decision in (Decision.DENY, Decision.REQUIRE_APPROVAL)
            else GovernanceEventKind.POLICY_CHECK
        )
        evt = GovernanceEvent(
            event_id=event_id or str(uuid.uuid4()),
            occurred_at=datetime.now(UTC).isoformat(),
            kind=kind,
            agent_id=self.agent_id,
            decision=str(result.decision),
            severity=result.severity,
            policy_name=result.policy_name or "default-allow",
            latency_ms=round(latency_ms, 3),
            attributes={
                "agent_type": self.agent_type,
                "department": self.department,
                "payload_hash": hashlib.sha256(payload.encode()).hexdigest(),
                "alert": result.alert,
                "policy_matched": result.policy_name or "default-allow",
            },
        )
        self._sink.emit([evt])
