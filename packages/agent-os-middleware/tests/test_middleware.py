import pytest
from kshetra.decision import Decision, DecisionResult
from kshetra.interceptor import ActionInterceptor


async def test_interceptor_stamps_action_type():
    interceptor = ActionInterceptor()
    result = await interceptor.intercept({"type": "tool_call", "tool": "http_request"})
    assert result["action_type"] == "tool_call"
    assert "intercepted_at" in result


async def test_interceptor_marks_unsupported_types():
    interceptor = ActionInterceptor()
    result = await interceptor.intercept({"type": "unknown_action"})
    assert result["supported"] is False


def test_decision_deny_raises():
    result = DecisionResult(decision=Decision.DENY, policy_name="test-policy", severity="high", alert=False)
    with pytest.raises(PermissionError, match="test-policy"):
        result.apply({"type": "tool_call"})


def test_decision_allow_passes():
    result = DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False)
    out = result.apply({"type": "tool_call"})
    assert out["governance"]["decision"] == Decision.ALLOW
    assert out["governance"]["policy"] is None


def test_decision_redact_replaces_payload():
    result = DecisionResult(decision=Decision.REDACT, policy_name="pii-policy", severity="high", alert=False)
    out = result.apply({"type": "tool_call", "payload": "sensitive data"})
    assert out["payload"] == "[REDACTED]"
    assert out["governance"]["decision"] == Decision.REDACT
