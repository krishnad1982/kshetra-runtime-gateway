"""Global Kshetra configuration — configure once, use everywhere.

Set process-wide defaults with :func:`configure` (or env vars) instead of passing
``policy=``/``department=`` to every ``governed_tools`` / ``middleware`` /
``plugin`` call::

    import kshetra
    kshetra.configure(policy="kshetra-policy.yaml", department="finance")

    # ...anywhere, no repeated policy=:
    mw = kshetra.middleware(runtime="langchain")

Or via environment::

    KSHETRA_POLICY_PATH=./policies
    KSHETRA_DEPARTMENT=finance

Precedence for every setting: **explicit call argument > env var > configure() >
built-in default**. Env overrides in-code ``configure()`` (12-factor); an explicit
per-call argument still wins over everything.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from ._helpers import _dept_from_env_or_token

_DEFAULT_AGENT_ID = "kshetra-agent"


@dataclass
class _KshetraConfig:
    agent_id: str | None = None
    policy: str | list[str] | None = None
    department: str | None = None
    dsn: str | None = None
    gate_approvals: bool | None = None


_CONFIG = _KshetraConfig()


def configure(
    *,
    agent_id: str | None = None,
    policy: str | list[str] | None = None,
    department: str | None = None,
    dsn: str | None = None,
    gate_approvals: bool | None = None,
) -> None:
    """Set global Kshetra defaults. Only the arguments you pass are updated
    (partial merge); may be called more than once. Env vars still take precedence
    over these values; explicit per-call arguments take precedence over both.

    ``agent_id`` is the name shown on the dashboard for governed agents. Set it
    per-agent with the factory's ``agent_id=`` argument, or globally here.
    """
    if policy is not None:
        _CONFIG.policy = policy
    if department is not None:
        _CONFIG.department = department
    if dsn is not None:
        _CONFIG.dsn = dsn
    if gate_approvals is not None:
        _CONFIG.gate_approvals = gate_approvals
    if agent_id is not None:
        _CONFIG.agent_id = agent_id


def reset_config() -> None:
    """Clear all globally configured defaults (primarily for tests)."""
    _CONFIG.policy = None
    _CONFIG.department = None
    _CONFIG.dsn = None
    _CONFIG.gate_approvals = None
    _CONFIG.agent_id = None


# ── resolution (precedence: explicit > env > configure() > default) ─────────────


def resolve_policy(
    explicit: str | list[str] | None, *, default: str | None = None
) -> str | list[str] | None:
    """Resolve the policy path override. Precedence: explicit > env > configure()
    > `default`. `explicit` may be a single path or an ordered list of up to
    three paths — `[org_path, department_path, agent_path]` — merged with
    deny-wins-across-all-tiers precedence; a non-empty list is truthy, so it
    always wins over env/configure() without further resolution. `default`
    (typically a directory next to the caller's own file, not the process's
    CWD) is used only when nothing explicit/env/configured is set."""
    return explicit or os.getenv("KSHETRA_POLICY_PATH") or _CONFIG.policy or default


def resolve_department(explicit: str | None) -> str:
    if explicit:
        return explicit
    if env := os.getenv("KSHETRA_DEPARTMENT"):
        return env
    if _CONFIG.department:
        return _CONFIG.department
    # Azure-token claim → "default" (no env here; already checked above).
    return _dept_from_env_or_token()


def resolve_dsn(explicit: str | None) -> str:
    return explicit or os.getenv("KSHETRA_DSN") or _CONFIG.dsn or ""


def resolve_gate_approvals(explicit: bool | None) -> bool:
    if explicit is not None:
        return explicit
    return bool(_CONFIG.gate_approvals)


def resolve_agent_id(explicit: str | None) -> str:
    """Dashboard agent name. Precedence: explicit > env > configure() > default."""
    return (
        explicit
        or os.getenv("KSHETRA_AGENT_ID")
        or _CONFIG.agent_id
        or _DEFAULT_AGENT_ID
    )
