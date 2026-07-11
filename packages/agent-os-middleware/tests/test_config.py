"""Tests for kshetra.configure() global config + env defaults.

Precedence for every setting: explicit arg > env var > configure() > default.
"""
from __future__ import annotations

import pytest
from kshetra import configure, reset_config
from kshetra.compose import governed_tools
from kshetra.config import (
    resolve_agent_id,
    resolve_department,
    resolve_dsn,
    resolve_gate_approvals,
    resolve_policy,
)


@pytest.fixture(autouse=True)
def _clean_config(monkeypatch):
    """Isolate global config + relevant env vars for each test."""
    for var in ("KSHETRA_POLICY_PATH", "KSHETRA_DEPARTMENT", "KSHETRA_DSN", "KSHETRA_AGENT_ID"):
        monkeypatch.delenv(var, raising=False)
    reset_config()
    yield
    reset_config()


class _T:
    def __init__(self, name: str) -> None:
        self.name = name


# ── policy precedence ───────────────────────────────────────────────────────────

def test_policy_default_is_none():
    assert resolve_policy(None) is None


def test_policy_configure():
    configure(policy="cfg.yaml")
    assert resolve_policy(None) == "cfg.yaml"


def test_policy_env_overrides_configure(monkeypatch):
    configure(policy="cfg.yaml")
    monkeypatch.setenv("KSHETRA_POLICY_PATH", "env-policies")
    assert resolve_policy(None) == "env-policies"


def test_policy_explicit_overrides_env(monkeypatch):
    configure(policy="cfg.yaml")
    monkeypatch.setenv("KSHETRA_POLICY_PATH", "env-policies")
    assert resolve_policy("explicit.yaml") == "explicit.yaml"


def test_policy_default_used_only_when_nothing_else_set():
    assert resolve_policy(None, default="caller/policies") == "caller/policies"


def test_policy_default_not_used_when_configured():
    configure(policy="cfg.yaml")
    assert resolve_policy(None, default="caller/policies") == "cfg.yaml"


def test_policy_explicit_list_wins_over_everything(monkeypatch):
    """A non-empty list is truthy — it short-circuits env/configure()/default
    exactly like a single explicit string does."""
    configure(policy="cfg.yaml")
    monkeypatch.setenv("KSHETRA_POLICY_PATH", "env-policies")
    org, dept, agent = "org/", "dept/", "agent/"
    assert resolve_policy([org, dept, agent], default="caller/policies") == [org, dept, agent]


# ── department precedence ────────────────────────────────────────────────────────

def test_department_default():
    assert resolve_department(None) == "default"


def test_department_configure():
    configure(department="finance")
    assert resolve_department(None) == "finance"


def test_department_env_overrides_configure(monkeypatch):
    configure(department="finance")
    monkeypatch.setenv("KSHETRA_DEPARTMENT", "legal")
    assert resolve_department(None) == "legal"


def test_department_explicit_overrides_all(monkeypatch):
    configure(department="finance")
    monkeypatch.setenv("KSHETRA_DEPARTMENT", "legal")
    assert resolve_department("hr") == "hr"


# ── dsn + gate_approvals ─────────────────────────────────────────────────────────

def test_dsn_precedence(monkeypatch):
    assert resolve_dsn(None) == ""
    configure(dsn="cfg-dsn")
    assert resolve_dsn(None) == "cfg-dsn"
    monkeypatch.setenv("KSHETRA_DSN", "env-dsn")
    assert resolve_dsn(None) == "env-dsn"
    assert resolve_dsn("explicit-dsn") == "explicit-dsn"


def test_gate_approvals_precedence():
    assert resolve_gate_approvals(None) is False
    configure(gate_approvals=True)
    assert resolve_gate_approvals(None) is True
    assert resolve_gate_approvals(False) is False  # explicit wins


# ── agent_id (dashboard name) precedence ─────────────────────────────────────────

def test_agent_id_default():
    assert resolve_agent_id(None) == "kshetra-agent"


def test_agent_id_configure():
    configure(agent_id="TravelAgent")
    assert resolve_agent_id(None) == "TravelAgent"


def test_agent_id_env_overrides_configure(monkeypatch):
    configure(agent_id="TravelAgent")
    monkeypatch.setenv("KSHETRA_AGENT_ID", "env-agent")
    assert resolve_agent_id(None) == "env-agent"


def test_agent_id_explicit_overrides_all(monkeypatch):
    configure(agent_id="TravelAgent")
    monkeypatch.setenv("KSHETRA_AGENT_ID", "env-agent")
    assert resolve_agent_id("explicit-agent") == "explicit-agent"


def test_configure_agent_id_flows_into_runner():
    from unittest.mock import AsyncMock, patch

    from kshetra.runner import GovernanceRunner

    configure(agent_id="TravelAgent")
    q = AsyncMock()
    q.start = AsyncMock()
    q.enqueue = AsyncMock()
    with patch("kshetra.runner.build_queue", return_value=q), \
         patch("kshetra.runner._discover_policy_packages", return_value=[]):
        runner = GovernanceRunner(agent_type="maf")   # no agent_id passed
    assert runner.agent_id == "TravelAgent"


# ── configure() flows into the factories ────────────────────────────────────────

def test_configure_policy_flows_into_governed_tools(tmp_path):
    pol = tmp_path / "p.yaml"
    pol.write_text(
        "apiVersion: governance.kshetra/v1\nname: t\nrules:\n"
        "  - name: b\n    trigger: tool\n    condition:\n      tool_in: [send_email]\n"
        "    action: deny\n",
        encoding="utf-8",
    )
    configure(policy=str(pol))
    kept = governed_tools([_T("get_weather"), _T("send_email")])  # no policy= passed
    assert [t.name for t in kept] == ["get_weather"]


def test_governed_tools_merges_tool_rules_from_org_and_dept_paths(tmp_path):
    """policy=[org, dept] merges trigger:tool rules from BOTH paths."""
    org = tmp_path / "org"
    dept = tmp_path / "dept"
    org.mkdir()
    dept.mkdir()
    (org / "org.yaml").write_text(
        "rules:\n  - name: o\n    trigger: tool\n    condition:\n      tool_in: [send_email]\n"
        "    action: deny\n",
        encoding="utf-8",
    )
    (dept / "dept.yaml").write_text(
        "rules:\n  - name: d\n    trigger: tool\n    condition:\n      tool_in: [delete_file]\n"
        "    action: deny\n",
        encoding="utf-8",
    )
    kept = governed_tools(
        [_T("get_weather"), _T("send_email"), _T("delete_file")],
        policy=[str(org), str(dept)],
    )
    assert [t.name for t in kept] == ["get_weather"]


def test_reset_config_clears_defaults():
    configure(policy="cfg.yaml", department="finance")
    reset_config()
    assert resolve_policy(None) is None
    assert resolve_department(None) == "default"
