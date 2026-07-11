"""KshetraLangChainAdapter — LangChainKernel wired to KshetraEventSink."""
from __future__ import annotations

import asyncio
import os
from typing import Any

from agent_os import GovernanceEventProcessor
from agent_os.integrations import LangChainKernel
from agent_os.integrations.base import GovernancePolicy

from .._helpers import _dept_from_env_or_token, _discover_policy_version
from ..sink import KshetraEventSink
from ..wal import build_queue


class KshetraLangChainAdapter:
    """Wraps AGT LangChainKernel and routes governance events to Kshetra backend.

    Usage::

        from kshetra.adapters import KshetraLangChainAdapter

        adapter = KshetraLangChainAdapter(
            policy=GovernancePolicy(allowed_tools=["search", "calculator"]),
            agent_id="research-agent",
        )
        agent = create_agent(model=..., tools=[...], middleware=[adapter.as_middleware()])
    """

    def __init__(
        self,
        *,
        policy: GovernancePolicy | None = None,
        allowed_tools: list[str] | None = None,
        agent_id: str = "langchain-agent",
        dsn: str | None = None,
        department: str | None = None,
        timeout_seconds: float = 300.0,
    ) -> None:
        self._agent_id = agent_id
        self._dsn = dsn or os.getenv("KSHETRA_DSN", "")
        self._department = department or _dept_from_env_or_token()
        self._policy_version = _discover_policy_version()
        # Build a GovernancePolicy from an allowlist when no explicit policy is
        # given. AGT/LangChain supports an allowlist only (no deny-list).
        if policy is None and allowed_tools:
            policy = GovernancePolicy(name=agent_id, allowed_tools=allowed_tools)
        self._policy = policy
        self._timeout_seconds = timeout_seconds
        self._kernel: LangChainKernel | None = None
        self._processor: GovernanceEventProcessor | None = None

    def _ensure_initialized(self) -> None:
        if self._kernel is not None:
            return
        queue = build_queue(self._dsn)
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        sink = KshetraEventSink(
            queue,
            department=self._department,
            policy_version=self._policy_version,
            loop=loop,
        )
        self._processor = GovernanceEventProcessor()
        self._processor.add_sink(sink)
        self._kernel = LangChainKernel(
            policy=self._policy,
            timeout_seconds=self._timeout_seconds,
            evaluator=self._processor,
        )

    def as_middleware(self) -> Any:
        """Return the AGT GovernanceMiddleware for use in LangChain agent creation."""
        self._ensure_initialized()
        return self._kernel.as_middleware()  # type: ignore[union-attr]
