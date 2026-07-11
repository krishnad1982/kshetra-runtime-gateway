"""Composition-first governance factories.

Compose Kshetra governance into an agent **at construction** via the framework's
native extension point. There is no framework-name detection and no retrofit: the
factory you call is your explicit, deliberate choice of extension point.

All factories read the SAME Kshetra policy (tool allow/deny derived from
``trigger: tool`` rules) and emit to the SAME ``KshetraEventSink``.

    from kshetra import governed_tools, middleware, plugin

    # Tools — portable; guard tools before handing them to the agent
    agent = create_agent(model=llm, tools=governed_tools([t1, t2], policy="./policies"))

    # Middleware — LangChain/LangGraph create_agent, or MAF Agent
    agent = create_agent(model=llm, tools=[...],
                         middleware=[middleware(runtime="langchain", policy="./policies")])

    # Plugin — Google ADK
    runner = InMemoryRunner(agent=root_agent, plugins=[plugin(policy="./policies")])

``policy=`` accepts a single path, or an ordered list ``[org_path, department_path,
agent_path]`` (1-3 entries) merged with deny-wins-across-all-tiers precedence —
org-wide rules apply to everyone, department rules layer on top, agent-specific
rules layer on top of that; a DENY at any level beats an ALLOW at any other level.
This lets an organization host org-wide policies at one shared location (a network
share, a mounted/synced storage account, an installed policy package) while each
agent keeps only its own agent-specific rules locally — no copying org policy files
into every agent's repo.

When ``policy=`` is omitted entirely (and no env var / ``configure()`` default is
set), the fallback is a ``policies/`` directory next to the **calling file**
(resolved via the caller's own stack frame, not the process's current working
directory) — so policy resolution never silently depends on where the process
happens to be launched from.
"""
from __future__ import annotations

import inspect
import logging
from pathlib import Path
from typing import Any

from ._helpers import _discover_policy_packages, _extract_tool_capability_lists
from .config import resolve_department, resolve_dsn, resolve_policy

log = logging.getLogger(__name__)


def _caller_default_policy_dir(stacklevel: int = 2) -> str:
    """'policies' next to the calling file, not the process's CWD.

    ``stacklevel=2`` from *this* function's own frame lands on the direct
    caller of whichever public factory (``governed_tools``/``middleware``/
    ``plugin``) invoked this helper from its own top-level body — i.e. the
    user's actual call site, not an intermediate internal frame.
    """
    frame = inspect.stack()[stacklevel]
    return str(Path(frame.filename).resolve().parent / "policies")


def _resolve(policy: str | list[str] | None, department: str | None):
    """Derive (allowed_tools, denied_tools, department, dsn) from every configured
    policy path (org/department/agent, if `policy` is a list) — applying global
    config + env defaults (precedence: explicit > env > configure() > default).
    `policy` must already be fully resolved (concrete) by the caller — this does
    not apply the caller-relative default itself."""
    if isinstance(policy, list):
        paths: list[Path] = []
        for p in policy:
            if p:
                paths.extend(_discover_policy_packages(p))
    else:
        paths = _discover_policy_packages(resolve_policy(policy))
    allowed, denied = _extract_tool_capability_lists(paths)
    return allowed, denied, resolve_department(department), resolve_dsn(None)


def _tool_name(tool: Any) -> str:
    return (
        getattr(tool, "name", None)
        or getattr(tool, "__name__", None)
        or type(tool).__name__
    )


def governed_tools(
    tools: list[Any],
    *,
    policy: str | list[str] | None = None,
    department: str | None = None,
) -> list[Any]:
    """Return the subset of ``tools`` permitted by the Kshetra policy.

    Governs tools *before* they reach the agent (the most portable capability —
    works with any framework that takes a list of tools). Name-based allow/deny
    from ``trigger: tool`` rules:

    - ``tool_in`` (deny-list) → matching tools are removed.
    - ``tool_not_in`` (allow-list) → only listed tools are kept.

    ``policy`` accepts a single path or an ordered ``[org, department, agent]``
    list (see module docstring). Removed tools are logged (never silently dropped).
    """
    resolved_policy = resolve_policy(policy, default=_caller_default_policy_dir())
    allowed, denied, _dept, _dsn = _resolve(resolved_policy, department)
    if not allowed and not denied:
        return list(tools)

    kept: list[Any] = []
    dropped: list[str] = []
    for tool in tools:
        name = _tool_name(tool)
        if denied and name in denied:
            dropped.append(name)
        elif allowed is not None and name not in allowed:
            dropped.append(name)
        else:
            kept.append(tool)

    if dropped:
        log.warning(
            "governed_tools: removed %d tool(s) blocked by Kshetra policy: %s",
            len(dropped),
            dropped,
        )
    return kept


def middleware(
    *,
    runtime: str,
    policy: str | list[str] | None = None,
    department: str | None = None,
    agent_id: str | None = None,
    gate_approvals: bool | None = None,
) -> Any:
    """Native governance middleware to compose at construction.

    ``runtime`` is your explicit choice of target runtime (not detection):

    - ``"langchain"`` — a single Kshetra-native LangChain ``AgentMiddleware`` for
      ``create_agent(middleware=[...])`` (covers LangChain and LangGraph, which
      ``create_agent`` produces). Full Kshetra fidelity: prompt deny, response
      redaction, tool allow **and** deny, approval gate, events.
    - ``"maf"`` — a list of Microsoft Agent Framework middleware for
      ``Agent(..., middleware=[...])``. Same full-fidelity governance.

    ``policy`` accepts a single path or an ordered ``[org, department, agent]``
    list (see module docstring).

    ``gate_approvals=True`` raises ``ApprovalRequiredError`` and holds execution on
    a REQUIRE_APPROVAL decision (otherwise it is audited and allowed through).
    """
    from .runner import GovernanceRunner
    resolved_policy = resolve_policy(policy, default=_caller_default_policy_dir())
    rt = runtime.lower()

    if rt in ("langchain", "langgraph"):
        # Kshetra-native middleware runs the full policy engine via GovernanceRunner
        # — no reliance on AGT's allow-list-only GovernancePolicy.
        from .binding.langchain import KshetraLangChainMiddleware
        runner = GovernanceRunner(
            agent_id=agent_id, agent_type="langchain",
            department=department, policy=resolved_policy, gate_approvals=gate_approvals,
        )
        return KshetraLangChainMiddleware(runner)

    if rt == "maf":
        # Kshetra-native middleware: one AgentMiddleware (prompt/response) + one
        # FunctionMiddleware (tools), sharing a single GovernanceRunner.
        from .binding.maf import KshetraMAFAgentMiddleware, KshetraMAFFunctionMiddleware
        runner = GovernanceRunner(
            agent_id=agent_id, agent_type="maf",
            department=department, policy=resolved_policy, gate_approvals=gate_approvals,
        )
        return [KshetraMAFAgentMiddleware(runner), KshetraMAFFunctionMiddleware(runner)]

    raise ValueError(
        f"Unknown middleware runtime {runtime!r}; expected 'langchain' or 'maf'."
    )


def plugin(
    *,
    policy: str | list[str] | None = None,
    department: str | None = None,
    agent_id: str | None = None,
    gate_approvals: bool | None = None,
) -> Any:
    """Google ADK governance plugin to register at construction.

    Kshetra-native — runs the full policy engine via ``GovernanceRunner`` at
    ADK's native ``BasePlugin`` hooks (prompt deny, response redaction, tool
    allow **and** deny, approval gate, events), not AGT's kernel.

    ``policy`` accepts a single path or an ordered ``[org, department, agent]``
    list (see module docstring).

    Pass into the ADK Runner's plugin list, e.g.
    ``InMemoryRunner(agent=root_agent, plugins=[plugin(policy="./policies")])``.
    """
    from .binding.adk import KshetraADKPlugin
    from .runner import GovernanceRunner
    resolved_policy = resolve_policy(policy, default=_caller_default_policy_dir())
    runner = GovernanceRunner(
        agent_id=agent_id, agent_type="google_adk",
        department=department, policy=resolved_policy, gate_approvals=gate_approvals,
    )
    return KshetraADKPlugin(runner)
