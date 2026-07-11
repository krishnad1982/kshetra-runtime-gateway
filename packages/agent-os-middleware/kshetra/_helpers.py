"""Shared governance helpers — policy discovery, department resolution, and
tool-capability extraction.

Historically this module also held the ``govern(agent)`` retrofit wrapper and
``GovernedAgent`` proxy. Those were removed: Kshetra governance is now
composition-only (see ``kshetra.compose`` — ``governed_tools`` / ``middleware`` /
``plugin`` — and ``kshetra.runner.GovernanceRunner``). This module keeps only the
framework-neutral helpers those composition paths depend on.
"""
from __future__ import annotations

import base64
import json
import logging
import os
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger(__name__)

# OTel tracer — silently absent when opentelemetry-api is not installed
_OTEL_TRACER: Any = None
try:
    from opentelemetry import trace as _otel_trace
    _OTEL_TRACER = _otel_trace.get_tracer("kshetra.governance")
except ImportError:
    pass


def _discover_policy_packages(policy_override: str | None = None) -> list[Path]:
    """Collect policy paths from installed kshetra.policies entry points + an
    explicit override. No implicit CWD-relative fallback — callers (kshetra.compose)
    are responsible for supplying a concrete default (e.g. a directory relative to
    the caller's own file) when nothing explicit/env/configured is set."""
    paths: list[Path] = []
    try:
        from importlib.metadata import entry_points
        for ep in entry_points(group="kshetra.policies"):
            try:
                fn = ep.load()
                paths.extend(Path(p) for p in fn())
            except Exception:
                log.debug("Policy package %s failed to load", ep.name, exc_info=True)
    except Exception:
        pass
    if policy_override:
        override_path = Path(policy_override)
        if not override_path.exists():
            log.warning(
                "Policy path %s does not exist — no rules will be loaded from it. "
                "Governance will fall through to the policy's default_action (or "
                "allow, if fail_open) for every request. Check the path passed to "
                "policy= / kshetra.configure(policy=...) / KSHETRA_POLICY_PATH.",
                override_path,
            )
        paths.append(override_path)
    return paths


def _discover_policy_version() -> str | None:
    """Return version string of the first installed kshetra.policies package, if any."""
    try:
        from importlib.metadata import entry_points, version
        eps = list(entry_points(group="kshetra.policies"))
        if eps:
            return version(eps[0].dist.name)
    except Exception:
        pass
    return None


def _dept_from_env_or_token() -> str:
    """Resolve department: KSHETRA_DEPARTMENT env var → Azure AD token claim → 'default'."""
    if d := os.getenv("KSHETRA_DEPARTMENT"):
        return d
    try:
        from azure.identity import DefaultAzureCredential
        token = DefaultAzureCredential().get_token("api://kshetra/.default").token
        payload = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
        for g in payload.get("groups") or payload.get("roles") or []:
            if str(g).startswith("dept:"):
                return str(g)[5:]
    except Exception:
        pass
    return "default"


def _extract_tool_capability_lists(
    policy_paths: list[Path],
) -> tuple[list[str] | None, list[str] | None]:
    """Derive (allowed_tools, denied_tools) from org-tier ``trigger: tool`` rules.

    Single source of truth — the same Kshetra policy that drives prompt/response
    declares tool capability::

        action: deny  + condition.tool / tool_in   → denied_tools
        action: deny  + condition.tool_not_in       → allowed_tools (allowlist)
        action: allow + condition.tool / tool_in    → allowed_tools

    Returns (None, None) when no tool rules exist so callers keep default
    behavior instead of an empty allowlist that would block every tool.
    """
    allowed: list[str] = []
    denied: list[str] = []

    def _rules_from(path: Path) -> list[dict]:
        try:
            files = (
                sorted(path.glob("*.yaml")) + sorted(path.glob("*.yml"))
                if path.is_dir()
                else [path]
            )
            out: list[dict] = []
            for p in files:
                data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                out.extend(data.get("policies") or data.get("rules") or [])
            return out
        except Exception:
            log.debug("Tool-rule extraction failed for %s", path, exc_info=True)
            return []

    for path in policy_paths:
        if not path.exists():
            continue
        for rule in _rules_from(path):
            if rule.get("trigger") != "tool":
                continue
            cond = rule.get("condition") or {}
            action = str(rule.get("action", "allow")).lower()
            names: list[str] = []
            if isinstance(cond.get("tool"), str):
                names.append(cond["tool"])
            if isinstance(cond.get("tool_in"), list):
                names.extend(str(t) for t in cond["tool_in"])
            if action == "deny":
                denied.extend(names)
                if isinstance(cond.get("tool_not_in"), list):
                    allowed.extend(str(t) for t in cond["tool_not_in"])
            elif action == "allow":
                allowed.extend(names)

    return (
        list(dict.fromkeys(allowed)) or None,
        list(dict.fromkeys(denied)) or None,
    )


def _warn_denylist_unsupported(framework: str, denied_tools: list[str] | None) -> None:
    """Warn when a policy declares denied tools a framework can't enforce (allowlist-only)."""
    if denied_tools:
        log.warning(
            "Policy declares denied tools %s but framework '%s' only supports an "
            "allowlist — these deny rules will NOT be enforced. Use tool_not_in "
            "(allowlist) instead of tool_in for %s agents.",
            denied_tools, framework, framework,
        )
