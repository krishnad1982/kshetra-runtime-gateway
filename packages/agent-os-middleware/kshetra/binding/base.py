"""Capability contract for composition-based governance bindings.

Governance is composed into an agent at construction via the framework's native
extension point. A binding is chosen by *capability* (which extension point a
target exposes), never by framework name. Each binding covers one or more of the
four governance surfaces and declares its tool-governance capability.

There is deliberately no ``wrap(agent)`` / retrofit method here — retrofit was
removed (see the architecture decision). Bindings only *produce* something you
compose at construction: a middleware, a plugin, or guarded tools.
"""
from __future__ import annotations

from enum import StrEnum


class Surface(StrEnum):
    """The four framework-neutral governance surfaces (== policy ``trigger:``)."""

    PROMPT = "prompt"
    TOOL = "tool"
    RESPONSE = "response"
    ANY = "any"


class ToolCapability(StrEnum):
    """What tool-governance a binding's native enforcement point supports."""

    ALLOW_DENY = "allow_deny"   # allow-list + deny-list (MAF/ADK/OpenAI, tool guards)
    ALLOW_ONLY = "allow_only"   # allow-list only (LangChain/CrewAI GovernancePolicy)
    NONE = "none"


class Capability(StrEnum):
    """The native extension point a binding composes into."""

    COMPOSE_TOOLS = "compose_tools"           # guard tools before they reach the agent
    COMPOSE_MIDDLEWARE = "compose_middleware"  # construction middleware=[...] hook
    COMPOSE_PLUGIN = "compose_plugin"          # plugin/hook registration API
