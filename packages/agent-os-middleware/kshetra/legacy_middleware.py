"""MAFGovernanceMiddleware — wraps any MAF agent with Kshetra policy enforcement."""
from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from .decision import Decision, DecisionResult
from .evaluator import PolicyEvaluator
from .interceptor import ActionInterceptor

if TYPE_CHECKING:
    from audit_logger import AuditEmitter

log = logging.getLogger(__name__)


class MAFGovernanceMiddleware:
    """Zero-code-change governance wrapper for MAF agents."""

    def __init__(
        self,
        agent: Any,
        policy_path: str | None = None,
        audit_backend: str = "postgres",
        fail_open: bool = True,
        *,
        evaluator: PolicyEvaluator | None = None,
        audit_emitter: AuditEmitter | None = None,
    ) -> None:
        if evaluator is not None:
            self._evaluator = evaluator
        elif policy_path is not None:
            self._evaluator = PolicyEvaluator(policy_path, fail_open=fail_open)
        else:
            raise ValueError("Either policy_path or evaluator must be provided")
        self.agent = agent
        self._interceptor = ActionInterceptor()
        self._audit_backend = audit_backend
        self._fail_open = fail_open
        self._audit_emitter = audit_emitter

    @property
    def policy_count(self) -> int:
        return self._evaluator.policy_count

    def reload_policies(self) -> None:
        self._evaluator.reload()

    async def run(self, *args: Any, **kwargs: Any) -> Any:
        return await self.agent.run(*args, **kwargs)

    async def execute_action(self, action: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        try:
            intercepted = await self._interceptor.intercept(action)
            result = await self._evaluator.evaluate(intercepted)
            latency_ms = (time.perf_counter() - t0) * 1000
            self._log_decision(result, latency_ms)
            await self._emit(intercepted, result, latency_ms)
            output = result.apply(intercepted)
            return {**output, "latency_ms": latency_ms}
        except PermissionError:
            raise
        except Exception:
            log.exception("Governance middleware error; fail_open=%s", self._fail_open)
            if not self._fail_open:
                raise
            degraded_output = {
                **action,
                "governance": {"decision": Decision.ALLOW, "policy": None},
                "degraded": True,
            }
            await self._emit_degraded(action)
            return degraded_output

    async def _emit(
        self, intercepted: dict[str, Any], result: DecisionResult, latency_ms: float
    ) -> None:
        if self._audit_emitter is None:
            return
        try:
            from audit_logger import AuditEvent

            event = AuditEvent(
                agent_id=intercepted.get("agent_id", "unknown"),
                agent_type=intercepted.get("agent_type", "maf"),
                action_type=intercepted.get("action_type", "unknown"),
                policy_matched=result.policy_name,
                decision=str(result.decision.value),
                severity=result.severity,
                latency_ms=latency_ms,
                payload=intercepted.get("payload"),
                metadata=intercepted.get("metadata", {}),
                alert=result.alert,
            )
            await self._audit_emitter.emit(event)
        except Exception:
            log.exception("Audit emit failed — continuing")

    async def _emit_degraded(self, action: dict[str, Any]) -> None:
        if self._audit_emitter is None:
            return
        try:
            from audit_logger import AuditEvent

            event = AuditEvent(
                agent_id=action.get("agent_id", "unknown"),
                agent_type=action.get("agent_type", "maf"),
                action_type=action.get("type", action.get("action_type", "unknown")),
                policy_matched=None,
                decision=Decision.ALLOW.value,
                severity="low",
                latency_ms=0.0,
                payload=action.get("payload"),
                metadata={**action.get("metadata", {}), "degraded": True},
            )
            await self._audit_emitter.emit(event)
        except Exception:
            log.exception("Audit emit (degraded) failed — continuing")

    def _log_decision(self, result: DecisionResult, latency_ms: float) -> None:
        log.debug(
            "decision=%s policy=%s severity=%s latency_ms=%.3f",
            result.decision,
            result.policy_name,
            result.severity,
            latency_ms,
        )
