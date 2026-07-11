"""Tests for shared governance helpers in kshetra._helpers.

The retrofit govern()/GovernedAgent/detection are removed (composition-only);
their behavioral coverage now lives in test_runner.py and the binding tests.
This file covers the surviving framework-neutral helpers.
"""
from __future__ import annotations

from pathlib import Path

from kshetra._helpers import (
    _dept_from_env_or_token,
    _discover_policy_packages,
    _extract_tool_capability_lists,
)

# ── department resolution ──────────────────────────────────────────────────────

def test_reads_department_from_env(monkeypatch):
    monkeypatch.setenv("KSHETRA_DEPARTMENT", "finance")
    assert _dept_from_env_or_token() == "finance"


def test_defaults_department_to_default(monkeypatch):
    monkeypatch.delenv("KSHETRA_DEPARTMENT", raising=False)
    # No Azure token available in tests → falls back to "default".
    assert _dept_from_env_or_token() == "default"


# ── policy discovery ────────────────────────────────────────────────────────────

def test_discover_policy_packages_includes_override(tmp_path):
    pol = tmp_path / "custom"
    pol.mkdir()
    paths = _discover_policy_packages(str(pol))
    assert pol in paths


def test_discover_policy_packages_empty_when_none(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no ./policies here
    assert _discover_policy_packages(None) == []


def test_discover_policy_packages_ignores_cwd_policies_dir(monkeypatch, tmp_path):
    """Regression guard: no implicit CWD-relative ./policies fallback anymore —
    even a real ./policies directory sitting in the CWD must NOT be picked up
    automatically. Callers (kshetra.compose) are responsible for an explicit
    caller-relative default; this function only returns entry-points + override."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "policies").mkdir()
    assert _discover_policy_packages(None) == []


def test_discover_policy_packages_warns_on_missing_override(tmp_path, caplog):
    """A misconfigured policy= path (e.g. wrong relative dir) must warn loudly —
    silently loading zero rules means every prompt falls through to allow."""
    import logging

    missing = tmp_path / "does-not-exist"
    with caplog.at_level(logging.WARNING, logger="kshetra._helpers"):
        paths = _discover_policy_packages(str(missing))
    assert missing in paths  # still included — PolicyEvaluator skips it safely
    assert "does not exist" in caplog.text


# ── tool-capability extraction (single source of truth) ─────────────────────────

def test_extract_none_when_no_policy_paths():
    assert _extract_tool_capability_lists([Path("/does/not/exist")]) == (None, None)
