#!/usr/bin/env python3
"""Seed the running stack with realistic test audit events.

Usage:
    python cli/seed_events.py
    python cli/seed_events.py --redis redis://localhost:6379 --count 50
"""
from __future__ import annotations

import argparse
import asyncio
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "packages"))

from audit_logger.emitter import AuditEmitter
from audit_logger.schema import AuditEvent

AGENTS = ["agent-alpha", "agent-beta", "agent-gamma", "agent-delta"]
AGENT_TYPES = ["maf", "langchain", "autogen", "custom"]
ACTIONS = ["tool_call", "file_read", "http_request", "db_query", "memory_write"]
TOOLS = ["bash", "python", "http_get", "query_db", "read_file", "write_file"]
POLICIES = ["deny-pii", "deny-credential-leak", "rate-limit-tool", "block-etc-read", None]
DECISIONS = ["allow", "allow", "allow", "allow", "deny", "redact"]  # weighted toward allow
SEVERITIES = ["low", "low", "medium", "high", "critical"]


def _make_event() -> AuditEvent:
    decision = random.choice(DECISIONS)
    severity = random.choice(SEVERITIES)
    policy = random.choice(POLICIES) if decision != "allow" else None
    alert = decision == "deny" and severity in ("high", "critical") and random.random() < 0.3
    return AuditEvent(
        agent_id=random.choice(AGENTS),
        agent_type=random.choice(AGENT_TYPES),
        action_type=random.choice(ACTIONS),
        policy_matched=policy,
        decision=decision,
        severity=severity,
        latency_ms=round(random.uniform(0.05, 8.5), 3),
        payload={"tool": random.choice(TOOLS), "args": ["--flag"]},
        metadata={"env": "dev", "region": "eastus"},
        alert=alert,
    )


async def seed(redis_url: str, count: int) -> None:
    try:
        import redis.asyncio as aioredis
        redis = await aioredis.from_url(redis_url, decode_responses=False)
        await redis.ping()
    except Exception as exc:
        print(f"Could not connect to Redis at {redis_url}: {exc}")
        print("Make sure Redis is running: docker compose up -d redis")
        sys.exit(1)

    emitter = AuditEmitter(redis)
    print(f"Emitting {count} events to {redis_url} ...\n")

    decisions: dict[str, int] = {}
    for i in range(count):
        event = _make_event()
        await emitter.emit(event)
        decisions[event.decision] = decisions.get(event.decision, 0) + 1
        print(f"  [{i+1:>3}/{count}] {event.decision:<6}  {event.action_type:<15}  agent={event.agent_id}")

    await redis.aclose()
    print(f"\nDone — {count} events pushed to Redis stream.")
    print(f"  allow={decisions.get('allow',0)}  deny={decisions.get('deny',0)}  redact={decisions.get('redact',0)}")
    print("\nThe fastapi flush loop writes them to Postgres every 5 s.")
    print("Refresh http://localhost:3000 in ~10 seconds to see the data.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed test audit events into the running stack.")
    parser.add_argument("--redis", default="redis://localhost:6379", help="Redis URL")
    parser.add_argument("--count", type=int, default=30, help="Number of events to emit")
    args = parser.parse_args()
    asyncio.run(seed(args.redis, args.count))


if __name__ == "__main__":
    main()
