"""Cedar policy engine — evaluates Cedar policies via the cedar-policy SDK."""
from __future__ import annotations

import importlib.util
import logging
from typing import Any

from ..decision import Decision, DecisionResult

log = logging.getLogger(__name__)

_CEDAR_AVAILABLE = importlib.util.find_spec("cedar_policy") is not None


class CedarEngine:
    """Evaluates Cedar policies. Requires the `cedar-policy` Python package.

    Install: pip install cedar-policy

    Policy contract — each .cedar file contains Cedar policy language::

        permit (principal, action == Action::"tool_call", resource)
        when { context has tool && context.tool == "python" };

        forbid (principal, action, resource)
        when { context has path && context.path like "/etc/*" };
    """

    def __init__(self) -> None:
        if not _CEDAR_AVAILABLE:
            log.warning(
                "cedar-policy package not installed — Cedar policies will not be evaluated. "
                "Run `pip install cedar-policy` to enable."
            )

    @property
    def available(self) -> bool:
        return _CEDAR_AVAILABLE

    async def evaluate(self, policy_text: str, action: dict[str, Any]) -> DecisionResult:
        if not _CEDAR_AVAILABLE:
            log.debug("Cedar unavailable; allowing action through")
            return DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False)

        try:
            import cedar_policy as cedar  # type: ignore[import]

            policy_set = cedar.PolicySet(policy_text)

            context_dict = {
                k: v for k, v in action.items()
                if isinstance(v, (str, int, bool)) and k not in ("agent_id", "action_type", "tool")
            }

            request = cedar.Request(
                principal=cedar.EntityUID.from_str(
                    f'Agent::"{action.get("agent_id", "unknown")}"'
                ),
                action=cedar.EntityUID.from_str(
                    f'Action::"{action.get("action_type", "unknown")}"'
                ),
                resource=cedar.EntityUID.from_str(
                    f'Resource::"{action.get("tool", "unknown")}"'
                ),
                context=cedar.Context.from_dict(context_dict),
            )

            response = cedar.Authorizer().is_authorized(
                request, policy_set, cedar.Entities()
            )
            denied = response.decision == cedar.Decision.Deny
            return DecisionResult(
                decision=Decision.DENY if denied else Decision.ALLOW,
                policy_name="cedar-policy",
                severity="high" if denied else "low",
                alert=denied,
            )
        except Exception:
            log.exception("Cedar evaluation error; allowing action through")
            return DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False)
