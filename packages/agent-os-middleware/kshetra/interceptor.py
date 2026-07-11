"""Action interceptor — captures every agent action before execution."""
from __future__ import annotations

import time
from typing import Any


class ActionInterceptor:
    """Intercepts tool calls, file I/O, HTTP requests, and memory operations."""

    SUPPORTED_ACTION_TYPES = {
        "tool_call",
        "file_read",
        "file_write",
        "http_request",
        "memory_read",
        "memory_write",
        "code_execution",
    }

    async def intercept(self, raw_action: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        action_type = raw_action.get("type", "unknown")
        enriched = {
            **raw_action,
            "intercepted_at": time.time(),
            "intercept_start": t0,
            "action_type": action_type,
            "supported": action_type in self.SUPPORTED_ACTION_TYPES,
        }
        return {**enriched, **self._enrich(action_type, raw_action)}

    def _enrich(self, action_type: str, action: dict[str, Any]) -> dict[str, Any]:
        if action_type == "tool_call":
            return {"tool": action.get("tool", action.get("name", ""))}
        if action_type in ("file_read", "file_write"):
            return {"path": action.get("path", action.get("file", ""))}
        if action_type == "http_request":
            return {"url": action.get("url", ""), "method": action.get("method", "GET").upper()}
        if action_type in ("memory_read", "memory_write"):
            return {"namespace": action.get("namespace", "default")}
        if action_type == "code_execution":
            return {"language": action.get("language", "python")}
        return {}
