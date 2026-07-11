"""Database and Redis connection helpers — pool creation, migrations."""
from __future__ import annotations

import hashlib
import os

import asyncpg
import redis.asyncio as aioredis


async def create_pool() -> asyncpg.Pool:
    return await asyncpg.create_pool(os.environ["POSTGRES_DSN"])


async def create_redis() -> aioredis.Redis:
    return await aioredis.from_url(
        os.environ.get("REDIS_URL", "redis://localhost:6379"),
        decode_responses=False,
    )


async def run_migrations(pool: asyncpg.Pool) -> None:
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    event_id       TEXT PRIMARY KEY,
                    timestamp      TIMESTAMPTZ NOT NULL,
                    agent_id       TEXT NOT NULL,
                    agent_type     TEXT NOT NULL,
                    action_type    TEXT NOT NULL,
                    policy_matched TEXT,
                    decision       TEXT NOT NULL,
                    severity       TEXT NOT NULL,
                    payload_hash   TEXT NOT NULL,
                    latency_ms     DOUBLE PRECISION NOT NULL,
                    metadata       JSONB DEFAULT '{}'
                )
                """
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_timestamp "
                "ON audit_events(timestamp DESC)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_agent_id "
                "ON audit_events(agent_id)"
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_audit_decision "
                "ON audit_events(decision)"
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS webhooks (
                    webhook_id TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
                    url        TEXT NOT NULL UNIQUE,
                    events     TEXT[] DEFAULT ARRAY['deny'],
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    active     BOOLEAN DEFAULT TRUE
                )
                """
            )
            # Added in M6: encrypted payload column for KMS-backed storage
            await conn.execute(
                "ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS encrypted_payload TEXT"
            )
            # Added in M7: alert flag — set when a policy fires with alert=True
            await conn.execute(
                "ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS alert BOOLEAN DEFAULT FALSE"
            )
            # Added in M9: per-deployment department label
            await conn.execute(
                "ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS department TEXT DEFAULT 'default'"
            )
            # Added in M10: policy package version for drift detection
            await conn.execute(
                "ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS policy_version TEXT"
            )
            # API keys — used by /api/v1/ingest Bearer auth
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS api_keys (
                    id         TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
                    key_hash   TEXT NOT NULL UNIQUE,
                    label      TEXT,
                    active     BOOLEAN DEFAULT TRUE,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
                """
            )
            # Departments — auto-registered by ingest on first event per dept
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS departments (
                    id         TEXT PRIMARY KEY,
                    name       TEXT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
                """
            )
            # Seed a dev API key on first startup
            dev_raw = os.getenv("KSHETRA_DEV_API_KEY", "dev")
            dev_hash = hashlib.sha256(dev_raw.encode()).hexdigest()
            await conn.execute(
                """
                INSERT INTO api_keys (key_hash, label)
                VALUES ($1, 'dev-key')
                ON CONFLICT (key_hash) DO NOTHING
                """,
                dev_hash,
            )
            # M5 — team column used by config.py DSN management routes
            await conn.execute(
                "ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS team TEXT"
            )
            # M5 — human-in-the-loop approval queue
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS approvals (
                    id           TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
                    event_id     TEXT REFERENCES audit_events(event_id),
                    agent_id     TEXT NOT NULL,
                    department   TEXT NOT NULL DEFAULT 'default',
                    status       TEXT NOT NULL DEFAULT 'pending',
                    comment      TEXT,
                    reviewed_by  TEXT,
                    created_at   TIMESTAMPTZ DEFAULT NOW(),
                    resolved_at  TIMESTAMPTZ
                )
                """
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_approvals_dept "
                "ON approvals(department, status)"
            )
            await conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_approvals_event_id "
                "ON approvals(event_id)"
            )
            # ── Phase 2: Agent Mesh (M9) ──────────────────────────────────────
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_identities (
                    agent_id      TEXT PRIMARY KEY,
                    did           TEXT,
                    trust_score   REAL DEFAULT 1.0,
                    ring_level    INT  DEFAULT 3,
                    registered_at TIMESTAMPTZ DEFAULT NOW(),
                    metadata      JSONB DEFAULT '{}'
                )
                """
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS a2a_communications (
                    id        TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
                    caller_id TEXT NOT NULL,
                    callee_id TEXT NOT NULL,
                    action    TEXT,
                    decision  TEXT,
                    timestamp TIMESTAMPTZ DEFAULT NOW()
                )
                """
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_a2a_caller "
                "ON a2a_communications(caller_id, timestamp)"
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS impersonation_alerts (
                    id               TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
                    agent_id         TEXT NOT NULL,
                    suspected_caller TEXT,
                    confidence       REAL,
                    resolved         BOOLEAN DEFAULT FALSE,
                    created_at       TIMESTAMPTZ DEFAULT NOW()
                )
                """
            )
            # ── Phase 2: Agent Runtime (M10) ──────────────────────────────────
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kill_switch_events (
                    id           TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
                    agent_id     TEXT NOT NULL,
                    action       TEXT NOT NULL,
                    reason       TEXT,
                    triggered_by TEXT,
                    created_at   TIMESTAMPTZ DEFAULT NOW()
                )
                """
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_kill_agent "
                "ON kill_switch_events(agent_id)"
            )
            # ── Phase 2: Agent SRE (M11) ──────────────────────────────────────
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS slos (
                    id          TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
                    agent_id    TEXT NOT NULL,
                    metric      TEXT NOT NULL,
                    target      REAL NOT NULL,
                    window_days INT  DEFAULT 30,
                    UNIQUE(agent_id, metric)
                )
                """
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS circuit_breakers (
                    agent_id      TEXT PRIMARY KEY,
                    state         TEXT NOT NULL DEFAULT 'closed',
                    failure_count INT  DEFAULT 0,
                    last_failure  TIMESTAMPTZ,
                    opened_at     TIMESTAMPTZ,
                    updated_at    TIMESTAMPTZ DEFAULT NOW()
                )
                """
            )
            # ── Phase 2: Compliance (M12) ──────────────────────────────────────
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS compliance_evidence (
                    id           TEXT PRIMARY KEY DEFAULT gen_random_uuid()::text,
                    framework    TEXT NOT NULL,
                    control_id   TEXT NOT NULL,
                    status       TEXT NOT NULL,
                    evidence     JSONB DEFAULT '{}',
                    evaluated_at TIMESTAMPTZ DEFAULT NOW()
                )
                """
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_compliance_framework "
                "ON compliance_evidence(framework, control_id)"
            )
