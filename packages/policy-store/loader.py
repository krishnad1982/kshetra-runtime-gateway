"""YAML policy loader with hot-reload support."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


class PolicyLoader:
    def __init__(self, policy_dir: str | Path) -> None:
        self._dir = Path(policy_dir)
        self._cache: dict[str, list[dict]] = {}

    def load_all(self) -> list[dict[str, Any]]:
        policies: list[dict] = []
        for path in sorted(self._dir.glob("**/*.yaml")):
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            bundle = data.get("policies", [])
            self._cache[str(path)] = bundle
            policies.extend(bundle)
        return policies

    def load_file(self, path: str | Path) -> list[dict[str, Any]]:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        return data.get("policies", [])
