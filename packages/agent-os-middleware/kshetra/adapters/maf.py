"""KshetraMAFAdapter — AGT MAF GovernancePolicyMiddleware + KshetraEventSink."""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Any

from agent_os import GovernanceEventProcessor
from agent_os.integrations.maf_adapter import (
    AuditLog,
    create_governance_middleware,
)

from .._helpers import _dept_from_env_or_token, _discover_policy_version
from ..sink import KshetraEventSink
from ..wal import build_queue

log = logging.getLogger(__name__)


class KshetraMAFAdapter:
    """Wraps AGT MAF governance middleware and routes events to Kshetra backend.

    This replaces the old MAFGovernanceMiddleware with AGT's native MAF adapter
    while keeping events flowing to the Kshetra dashboard.

    Usage::

        from kshetra.adapters import KshetraMAFAdapter

        middlewares = KshetraMAFAdapter(
            policy_directory="policies/",
            agent_id="hr-bot",
        ).get_middlewares()
        # Register middlewares with your MAF agent pipeline
    """

    def __init__(
        self,
        *,
        policy_directory: str | Path | None = None,
        allowed_tools: list[str] | None = None,
        denied_tools: list[str] | None = None,
        agent_id: str = "default-agent",
        enable_rogue_detection: bool = True,
        dsn: str | None = None,
        department: str | None = None,
    ) -> None:
        self._policy_directory = str(policy_directory) if policy_directory else None
        self._allowed_tools = allowed_tools
        self._denied_tools = denied_tools
        self._agent_id = agent_id
        self._enable_rogue_detection = enable_rogue_detection
        self._dsn = dsn or os.getenv("KSHETRA_DSN", "")
        self._department = department or _dept_from_env_or_token()
        self._policy_version = _discover_policy_version()

    def _build_audit_log(self) -> AuditLog:
        """Build an AGT AuditLog backed by KshetraEventSink."""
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
        processor = GovernanceEventProcessor()
        processor.add_sink(sink)
        audit_log = AuditLog()
        audit_log.add_sink(sink)  # type: ignore[attr-defined]
        return audit_log

    def get_middlewares(self) -> list[Any]:
        """Return AGT MAF middleware list for this agent pipeline."""
        try:
            audit_log = self._build_audit_log()
        except Exception:
            audit_log = None
        return create_governance_middleware(
            policy_directory=self._policy_directory,
            allowed_tools=self._allowed_tools,
            denied_tools=self._denied_tools,
            agent_id=self._agent_id,
            enable_rogue_detection=self._enable_rogue_detection,
            audit_log=audit_log,
        )

# Backward-compat alias — old code imported MAFGovernanceMiddleware
class MAFGovernanceMiddleware:
    """Backward-compatible shim. Use KshetraMAFAdapter.get_middlewares() for new code."""

    def __init__(
        self,
        agent: Any,
        *,
        policy_path: str | Path | None = None,
        emitter: Any = None,
    ) -> None:
        self._agent = agent
        self._adapter = KshetraMAFAdapter(
            policy_directory=policy_path,
            agent_id=getattr(agent, "name", "maf-agent"),
        )
        self._middlewares = self._adapter.get_middlewares()

    async def execute_action(self, action: dict) -> dict:
        return await self._agent.execute_action(action)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._agent, name)
