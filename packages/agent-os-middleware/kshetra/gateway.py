"""KshetraGateway — top-level façade: configure once, gateway.wrap(agent) per agent."""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

from .evaluator import PolicyEvaluator
from .legacy_middleware import MAFGovernanceMiddleware

log = logging.getLogger(__name__)


class KshetraGateway:
    """Configure once and wrap any number of MAF agents.

    Two modes:

    1. **Remote** (recommended for end users) — point at a running Kshetra platform.
       Governance is enforced by the platform; users need no local infrastructure.

         gateway = KshetraGateway(gateway_url="http://kshetra.company.com:8001")

    2. **Local** — load policies from a directory and evaluate in-process.
       Works with zero infrastructure (in-memory bus + log storage by default).

         gateway = KshetraGateway(policy_path="./policies")

    Evaluators are cached per policy_path — ten agents sharing the same policy
    directory load those policies exactly once.
    """

    def __init__(
        self,
        policy_path: str | None = None,
        gateway_url: str | None = None,
        audit_backend: str = "postgres",
        fail_open: bool = True,
        redis_client: Any = None,
    ) -> None:
        if gateway_url is None and policy_path is None:
            raise ValueError("Provide either gateway_url or policy_path")

        self._gateway_url = gateway_url
        self._default_policy_path = policy_path
        self._audit_backend = audit_backend
        self._fail_open = fail_open
        self._redis_client = redis_client
        self._evaluators: dict[str, PolicyEvaluator] = {}
        self._watch_tasks: list[asyncio.Task] = []
        self._audit_emitter = self._make_emitter(redis_client) if not gateway_url else None

    def _make_emitter(self, redis_client: Any) -> Any:
        if redis_client is None:
            return None
        try:
            from audit_logger import AuditEmitter
            from audit_logger.backends import NullStorageBackend, RedisStreamBackend
            kms = self._get_kms_backend()
            return AuditEmitter(
                RedisStreamBackend(redis_client),
                NullStorageBackend(),
                kms_backend=kms,
            )
        except ImportError:
            log.warning("audit_logger package not installed — audit emission disabled")
            return None

    @staticmethod
    def _get_kms_backend() -> Any:
        try:
            import os
            import sys
            sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "backend"))
            from kms import get_kms_backend
            return get_kms_backend()
        except Exception:
            return None

    def wrap(self, agent: Any, policy_path: str | None = None) -> Any:
        """Wrap an agent with governance.

        In remote mode, returns a RemoteGovernedAgent that calls the Kshetra
        platform's /evaluate endpoint — no local policy files or infrastructure needed.

        In local mode, returns a MAFGovernanceMiddleware that evaluates policies
        in-process. Optional policy_path overrides the gateway default.
        """
        if self._gateway_url:
            from .remote import RemoteGovernedAgent
            return RemoteGovernedAgent(agent, self._gateway_url)

        path = policy_path or self._default_policy_path
        evaluator = self._get_or_create_evaluator(path)
        return MAFGovernanceMiddleware(
            agent=agent,
            audit_backend=self._audit_backend,
            fail_open=self._fail_open,
            evaluator=evaluator,
            audit_emitter=self._audit_emitter,
        )

    def _get_or_create_evaluator(self, path: str) -> PolicyEvaluator:
        if path not in self._evaluators:
            self._evaluators[path] = PolicyEvaluator(
                path, fail_open=self._fail_open, redis_client=self._redis_client
            )
        return self._evaluators[path]

    async def start_watching(self, poll_interval: float = 2.0) -> None:
        """Spawn background tasks that reload each evaluator when its policy files change.
        No-op in remote mode (the platform handles policy reloading).
        """
        if self._gateway_url:
            return
        for path, evaluator in list(self._evaluators.items()):
            task = asyncio.create_task(
                self._watch_loop(path, evaluator, poll_interval),
                name=f"kshetra-watcher:{path}",
            )
            self._watch_tasks.append(task)

    def stop_watching(self) -> None:
        for task in self._watch_tasks:
            task.cancel()
        self._watch_tasks.clear()

    async def _watch_loop(
        self, path: str, evaluator: PolicyEvaluator, poll_interval: float
    ) -> None:
        def _snapshot() -> dict[str, float]:
            p = Path(path)
            if not p.exists():
                return {}
            files = p.glob("**/*.yaml") if p.is_dir() else [p]
            return {str(f): f.stat().st_mtime for f in files}

        mtimes = _snapshot()
        while True:
            await asyncio.sleep(poll_interval)
            current = _snapshot()
            if current != mtimes:
                mtimes = current
                evaluator.reload()
                log.info("Policies reloaded from %s (%d loaded)", path, evaluator.policy_count)
