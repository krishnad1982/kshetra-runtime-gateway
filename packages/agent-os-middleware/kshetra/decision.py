"""Decision types, result container, and governance errors."""
from __future__ import annotations

from enum import StrEnum
from typing import Any

_SUPPORTED_ADAPTER_FRAMEWORKS = ("langchain", "crewai", "openai_agents", "maf", "google_adk")


class KshetraUnsupportedFrameworkError(Exception):
    """Raised by govern() when no Kshetra adapter can be found for the agent's framework.

    Either the agent's framework is not yet supported, or the required framework
    package is not installed. Pass ``framework='prompt_response_only'`` to govern()
    to opt into prompt/response-only governance for fully custom agents.
    """

    def __init__(
        self,
        agent_class: str,
        *,
        detected: str = "",
        cause: Exception | None = None,
    ) -> None:
        supported = ", ".join(_SUPPORTED_ADAPTER_FRAMEWORKS)
        if cause:
            msg = (
                f"Kshetra adapter for framework '{detected}' could not be loaded "
                f"for agent '{agent_class}': {cause}. "
                f"Ensure the framework package is installed: "
                f"pip install kshetra-agent-os-middleware[{detected}]"
            )
        else:
            msg = (
                f"Cannot detect a supported framework for agent '{agent_class}' "
                f"(detected package prefix: '{detected}'). "
                f"Supported frameworks: {supported}. "
                f"For prompt/response-only governance on a custom agent, pass: "
                f"govern(agent, framework='prompt_response_only')"
            )
        super().__init__(msg)
        self.agent_class = agent_class
        self.detected = detected
        self.cause = cause


class Decision(StrEnum):
    ALLOW = "allow"
    DENY = "deny"
    REDACT = "redact"
    REQUIRE_APPROVAL = "require_approval"


class ApprovalRequiredError(Exception):
    """Raised by GovernedAgent when gate_approvals=True and a policy returns require_approval.

    Attributes:
        policy_name: Name of the policy that triggered the gate.
        event_id:    Audit event ID — use this to poll GET /api/v1/approvals/{event_id}
                     for the approval decision.
    """

    def __init__(self, message: str, *, policy_name: str | None = None, event_id: str | None = None) -> None:
        super().__init__(message)
        self.policy_name = policy_name
        self.event_id = event_id


class DecisionResult:
    def __init__(
        self,
        decision: Decision,
        policy_name: str | None,
        severity: str,
        alert: bool,
    ) -> None:
        self.decision = decision
        self.policy_name = policy_name
        self.severity = severity
        self.alert = alert

    def apply(self, action: dict[str, Any]) -> dict[str, Any]:
        if self.decision == Decision.DENY:
            raise PermissionError(f"Action blocked by policy '{self.policy_name}'")
        if self.decision == Decision.REDACT:
            action = {**action, "payload": "[REDACTED]"}
        return {**action, "governance": {"decision": self.decision, "policy": self.policy_name}}
