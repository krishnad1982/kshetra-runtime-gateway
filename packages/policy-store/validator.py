"""Policy schema validator."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

REQUIRED_FIELDS = {"name", "trigger", "action"}
VALID_ACTIONS = {"allow", "deny", "redact"}
VALID_TRIGGERS = {
    "tool_call", "file_read", "file_write", "http_request",
    "memory_read", "memory_write", "code_execution", "*",
}
VALID_SEVERITIES = {"low", "medium", "high", "critical"}


@dataclass
class ValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)


def validate_policy(policy: dict[str, Any]) -> ValidationResult:
    errors: list[str] = []

    for field_name in REQUIRED_FIELDS:
        if field_name not in policy:
            errors.append(f"Missing required field: '{field_name}'")

    if policy.get("action") not in VALID_ACTIONS:
        errors.append(f"Invalid action '{policy.get('action')}'. Must be one of: {VALID_ACTIONS}")

    if policy.get("trigger") not in VALID_TRIGGERS:
        errors.append(f"Invalid trigger '{policy.get('trigger')}'. Must be one of: {VALID_TRIGGERS}")

    if "severity" in policy and policy["severity"] not in VALID_SEVERITIES:
        errors.append(f"Invalid severity '{policy['severity']}'. Must be one of: {VALID_SEVERITIES}")

    return ValidationResult(valid=len(errors) == 0, errors=errors)


def validate_bundle(policies: list[dict[str, Any]]) -> list[ValidationResult]:
    return [validate_policy(p) for p in policies]
