#!/usr/bin/env python3
"""governance test-agent — runs a stub MAF agent through the governance middleware."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "packages" / "agent-os-middleware"))

from kshetra.middleware import MAFGovernanceMiddleware


class StubAgent:
    async def run(self, action: dict) -> dict:
        return {"result": "stub_ok", "action": action}


async def run_test(policy_path: str) -> None:
    agent = MAFGovernanceMiddleware(
        agent=StubAgent(),
        policy_path=policy_path,
        audit_backend="stdout",
    )

    test_actions = [
        {"type": "tool_call", "tool": "http_request", "url": "https://example.com/data"},
        {"type": "file_read", "path": "/etc/passwd"},
        {"type": "tool_call", "tool": "query_db", "payload": "SELECT * FROM users"},
    ]

    for action in test_actions:
        label = action.get("tool") or action.get("path") or action["type"]
        try:
            await agent.execute_action(action)
            print(f"  [ALLOW]  {action['type']} — {label}")
        except PermissionError as e:
            print(f"  [DENY]   {action['type']} — {e}")


def main() -> None:
    policy_path = sys.argv[1] if len(sys.argv) > 1 else "./policies"
    print(f"Running stub agent against policies in: {policy_path}\n")
    asyncio.run(run_test(policy_path))
    print("\nDone.")


if __name__ == "__main__":
    main()
