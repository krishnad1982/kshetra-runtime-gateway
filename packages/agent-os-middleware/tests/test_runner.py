"""Tests for GovernanceRunner — the framework-neutral governance core."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from kshetra.decision import ApprovalRequiredError, Decision, DecisionResult
from kshetra.runner import GovernanceRunner


def _mock_queue() -> AsyncMock:
    q = AsyncMock()
    q.start = AsyncMock()
    q.enqueue = AsyncMock()
    return q


def _runner(**kw) -> GovernanceRunner:
    with patch("kshetra.runner.build_queue", return_value=_mock_queue()), \
         patch("kshetra.runner._discover_policy_packages", return_value=[]):
        return GovernanceRunner(agent_id="a", agent_type="custom", department="data", **kw)


def _set_decision(runner: GovernanceRunner, result: DecisionResult) -> None:
    runner._evaluator.evaluate = AsyncMock(return_value=result)  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_guard_prompt_allows_and_emits():
    r = _runner()
    _set_decision(r, DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False))
    result = await r.guard_prompt("hello")
    assert result.decision == Decision.ALLOW
    r._queue.enqueue.assert_called_once()
    assert r._queue.enqueue.call_args[0][0]["decision"] == "allow"


@pytest.mark.asyncio
async def test_guard_prompt_deny_raises_permission_error():
    r = _runner()
    _set_decision(r, DecisionResult(decision=Decision.DENY, policy_name="block-x", severity="critical", alert=True))
    with pytest.raises(PermissionError, match="block-x"):
        await r.guard_prompt("bad")
    r._queue.enqueue.assert_called_once()
    assert r._queue.enqueue.call_args[0][0]["decision"] == "deny"


@pytest.mark.asyncio
async def test_guard_prompt_gate_raises_approval():
    r = _runner(gate_approvals=True)
    _set_decision(r, DecisionResult(decision=Decision.REQUIRE_APPROVAL, policy_name="needs-review", severity="high", alert=True))
    with pytest.raises(ApprovalRequiredError) as ei:
        await r.guard_prompt("sensitive")
    assert ei.value.policy_name == "needs-review"
    assert ei.value.event_id


@pytest.mark.asyncio
async def test_guard_prompt_approval_not_gated_when_disabled():
    r = _runner(gate_approvals=False)
    _set_decision(r, DecisionResult(decision=Decision.REQUIRE_APPROVAL, policy_name="needs-review", severity="high", alert=True))
    result = await r.guard_prompt("sensitive")  # no raise when gating off
    assert result.decision == Decision.REQUIRE_APPROVAL


@pytest.mark.asyncio
async def test_guard_response_redacts_email_and_phone():
    r = _runner()
    _set_decision(r, DecisionResult(decision=Decision.REDACT, policy_name="redact-pii", severity="high", alert=False))
    text = "Contact me at john@acme.com or 415-555-1212 please"
    out, result = await r.guard_response(text)
    assert "john@acme.com" not in out
    assert "415-555-1212" not in out
    assert "[REDACTED]" in out
    assert result.decision == Decision.REDACT


@pytest.mark.asyncio
async def test_guard_tool_deny_raises():
    r = _runner()
    _set_decision(r, DecisionResult(decision=Decision.DENY, policy_name="block-tool", severity="high", alert=True))
    with pytest.raises(PermissionError, match="send_email"):
        await r.guard_tool("send_email", {"to": "x@y.com"})
    assert r._queue.enqueue.call_args[0][0]["decision"] == "deny"


@pytest.mark.asyncio
async def test_guard_tool_allows():
    r = _runner()
    _set_decision(r, DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False))
    result = await r.guard_tool("get_weather", {"city": "paris"})
    assert result.decision == Decision.ALLOW


# ── policy=[org, dept, agent] positional splitting ───────────────────────────────

def _write_yaml(path, name, tool, action):
    path.mkdir(parents=True, exist_ok=True)
    (path / f"{name}.yaml").write_text(
        f"rules:\n  - name: {name}\n    trigger: tool_call\n    condition:\n"
        f"      tool: {tool}\n    action: {action}\n",
        encoding="utf-8",
    )


def test_policy_list_splits_positionally_org_dept_agent(tmp_path):
    org, dept, agent = tmp_path / "org", tmp_path / "dept", tmp_path / "agent"
    org.mkdir()
    _write_yaml(dept, "dept-rule", "t", "deny")
    _write_yaml(agent, "agent-rule", "t", "deny")

    with patch("kshetra.runner.build_queue", return_value=_mock_queue()):
        r = GovernanceRunner(
            agent_id="risk-bot", agent_type="custom", department="finance",
            policy=[str(org), str(dept), str(agent)],
        )

    # dept path keyed under GovernanceRunner's own department=
    assert "dept-rule" in [p["name"] for p in r._evaluator._dept_policies.get("finance", [])]
    # agent path keyed under GovernanceRunner's own agent_id
    assert "agent-rule" in [p["name"] for p in r._evaluator._agent_policies.get("risk-bot", [])]


def test_policy_list_with_only_org_and_dept(tmp_path):
    """A 2-entry list (no agent slot) still splits correctly — agent tier stays empty."""
    org, dept = tmp_path / "org", tmp_path / "dept"
    org.mkdir()
    _write_yaml(dept, "dept-rule", "t", "deny")

    with patch("kshetra.runner.build_queue", return_value=_mock_queue()):
        r = GovernanceRunner(
            agent_id="bot", agent_type="custom", department="finance",
            policy=[str(org), str(dept)],
        )

    assert "dept-rule" in [p["name"] for p in r._evaluator._dept_policies.get("finance", [])]
    assert r._evaluator._agent_policies == {}


def test_policy_single_string_is_org_only(tmp_path):
    """A plain string policy= behaves exactly as before — org tier only, no
    department/agent tier populated."""
    org = tmp_path / "org"
    _write_yaml(org, "org-rule", "t", "deny")

    with patch("kshetra.runner.build_queue", return_value=_mock_queue()):
        r = GovernanceRunner(
            agent_id="bot", agent_type="custom", department="finance", policy=str(org),
        )

    assert r._evaluator._dept_policies == {}
    assert r._evaluator._agent_policies == {}
