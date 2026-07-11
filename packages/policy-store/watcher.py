"""Live policy file watcher — triggers reload on change."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path


class PolicyWatcher:
    def __init__(
        self,
        policy_dir: str | Path,
        on_change: Callable[[], None],
        poll_interval: float = 2.0,
    ) -> None:
        self._dir = Path(policy_dir)
        self._on_change = on_change
        self._poll_interval = poll_interval
        self._mtimes: dict[str, float] = {}
        self._running = False

    async def start(self) -> None:
        self._running = True
        self._snapshot()
        while self._running:
            await asyncio.sleep(self._poll_interval)
            if self._changed():
                self._snapshot()
                self._on_change()

    def stop(self) -> None:
        self._running = False

    def _snapshot(self) -> None:
        self._mtimes = {
            str(p): p.stat().st_mtime
            for p in self._dir.glob("**/*.yaml")
        }

    def _changed(self) -> bool:
        current = {str(p): p.stat().st_mtime for p in self._dir.glob("**/*.yaml")}
        return current != self._mtimes
