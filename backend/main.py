"""Kshetra Runtime Gateway — FastAPI backend."""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "packages"))

from routers import (
    agents,
    approvals,
    compliance,
    config,
    departments,
    events,
    ingest,
    metrics,
    policies,
    policy_observatory,
    runtime,
    sre,
    trust_map,
    violations,
    webhooks,
    ws,
)

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = None
    redis = None

    # Stage 1 — connect to DB + run migrations atomically.
    # If either step fails, pool is cleared so app.state.pg_pool stays None
    # and all endpoints return {"status": "unavailable"} rather than crashing
    # with UndefinedTableError on a partial schema.
    try:
        from db import create_pool, create_redis, run_migrations

        pool = await create_pool()
        redis = await create_redis()
        await run_migrations(pool)
    except Exception:
        log.warning("Could not connect/migrate backends — starting without DB", exc_info=True)
        pool = None
        redis = None

    # Stage 2 — wire up emitter and dispatcher (skipped if DB unavailable).
    if pool:
        try:
            from audit_logger import AuditEmitter, get_event_bus, get_storage_backend
            from kms import get_kms_backend
            from webhooks import WebhookDispatcher

            kms = get_kms_backend()
            app.state.kms = kms
            dispatcher = WebhookDispatcher()
            await dispatcher.load_from_db(pool)
            app.state.webhook_dispatcher = dispatcher
            event_bus = get_event_bus(redis_client=redis)
            storage = get_storage_backend(pg_pool=pool)
            app.state.emitter = AuditEmitter(
                event_bus, storage, kms_backend=kms, on_alert=dispatcher.dispatch
            )
            app.state.event_bus = event_bus
            app.state.storage = storage
            log.info(
                "Connected — event_bus=%s storage=%s",
                type(event_bus).__name__,
                type(storage).__name__,
            )
        except Exception:
            log.warning("Emitter/dispatcher setup failed — audit emission disabled", exc_info=True)
            app.state.emitter = None
            app.state.webhook_dispatcher = None
            app.state.event_bus = None
            app.state.storage = None
    else:
        app.state.emitter = None
        app.state.webhook_dispatcher = None
        app.state.event_bus = None
        app.state.storage = None

    app.state.pg_pool = pool
    app.state.redis = redis

    # Fetch JWKS for OIDC token validation
    oidc_issuer = os.getenv("OIDC_ISSUER", "")
    if oidc_issuer:
        try:
            from auth.oidc import fetch_jwks
            async with httpx.AsyncClient() as client:
                app.state.jwks = await fetch_jwks(client, oidc_issuer)
            log.info("JWKS fetched from %s", oidc_issuer)
        except Exception:
            log.warning("Failed to fetch JWKS — auth may not work", exc_info=True)
            app.state.jwks = {}
    else:
        app.state.jwks = {}
        log.info("OIDC_ISSUER not set — auth bypass active (dev mode)")

    flush_task = retention_task = None
    if app.state.emitter:
        async def _flush_loop() -> None:
            while True:
                await asyncio.sleep(5)
                try:
                    count = await app.state.emitter.flush_to_store()
                    if count:
                        log.debug("Flushed %d audit events to store", count)
                except Exception:
                    log.exception("Audit flush error")

        async def _retention_loop() -> None:
            from audit_logger import RetentionManager as RM
            mgr = RM(int(os.getenv("AUDIT_RETENTION_DAYS", "90")))
            while True:
                await asyncio.sleep(86400)
                try:
                    deleted = await mgr.prune(pool)
                    log.info("Retention pruned %d audit events", deleted)
                except Exception:
                    log.exception("Retention prune error")

        flush_task = asyncio.create_task(_flush_loop(), name="kshetra-audit-flush")
        retention_task = asyncio.create_task(_retention_loop(), name="kshetra-audit-retention")

    yield

    if flush_task:
        flush_task.cancel()
    if retention_task:
        retention_task.cancel()
    event_bus = getattr(app.state, "event_bus", None)
    storage = getattr(app.state, "storage", None)
    if event_bus:
        await event_bus.close()
    if storage:
        await storage.close()
    if pool:
        await pool.close()


app = FastAPI(
    title="Kshetra Runtime Gateway",
    description="Enterprise Agentic AI Governance Platform",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(events.router, prefix="/api/v1")
app.include_router(approvals.router, prefix="/api/v1")
app.include_router(policies.router, prefix="/api/v1")
app.include_router(agents.router, prefix="/api/v1")
app.include_router(violations.router, prefix="/api/v1")
app.include_router(metrics.router, prefix="/api/v1")
app.include_router(webhooks.router, prefix="/api/v1")
app.include_router(compliance.router, prefix="/api/v1")
app.include_router(config.router, prefix="/api/v1")
app.include_router(ingest.router, prefix="/api/v1")
app.include_router(departments.router, prefix="/api/v1")
app.include_router(policy_observatory.router, prefix="/api/v1")
app.include_router(trust_map.router, prefix="/api/v1")
app.include_router(runtime.router, prefix="/api/v1")
app.include_router(sre.router, prefix="/api/v1")
app.include_router(ws.router)   # no prefix — path is /ws/events


@app.get("/api/v1/health", tags=["health"])
async def health() -> dict:
    status: dict = {"status": "ok", "service": "kshetra-gateway"}
    pg_pool = getattr(app.state, "pg_pool", None)
    redis = getattr(app.state, "redis", None)
    if pg_pool:
        try:
            await pg_pool.fetchval("SELECT 1")
            status["postgres"] = "ok"
        except Exception:
            status["postgres"] = "unavailable"
            status["status"] = "degraded"
    if redis:
        try:
            await redis.ping()
            status["redis"] = "ok"
        except Exception:
            status["redis"] = "unavailable"
            status["status"] = "degraded"
    return status
