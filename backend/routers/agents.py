from __future__ import annotations

from auth import require_role
from auth.oidc import CurrentUser, department_from_token, get_current_user
from fastapi import APIRouter, Depends, HTTPException, Query, Request

router = APIRouter(tags=["agents"])

_RBAC = require_role("auditor", "policy-editor", "admin")


@router.get("/agents", dependencies=[_RBAC])
async def list_agents(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    department: str | None = None,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"agents": [], "page": page, "page_size": page_size, "total": 0}

    conditions: list[str] = []
    params: list = []

    if department:
        params.append(department)
        conditions.append(f"department = ${len(params)}")

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    offset = (page - 1) * page_size

    async with pool.acquire() as conn:
        total: int = await conn.fetchval(
            f"SELECT COUNT(DISTINCT agent_id) FROM audit_events {where}", *params
        )
        rows = await conn.fetch(
            f"""
            SELECT
                ae.agent_id                                        AS agent_id,
                COUNT(*)                                           AS action_count,
                MAX(ae.timestamp)                                  AS last_seen,
                COUNT(*) FILTER (WHERE ae.decision = 'deny')       AS violation_count,
                AVG(ae.latency_ms)                                 AS avg_latency_ms,
                array_agg(DISTINCT ae.agent_type)                  AS agent_types,
                array_agg(DISTINCT ae.department)                  AS departments,
                COALESCE(MAX(ai.ring_level), 3)                    AS ring_level
            FROM audit_events ae
            LEFT JOIN agent_identities ai ON ai.agent_id = ae.agent_id
            {where}
            GROUP BY ae.agent_id
            ORDER BY last_seen DESC
            LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}
            """,
            *params, page_size, offset,
        )
    return {
        "agents": [dict(r) for r in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/agents/{agent_id}/health-score", dependencies=[_RBAC])
async def get_agent_health_score(agent_id: str, request: Request) -> dict:
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"agent_id": agent_id, "score": None, "reason": "Database unavailable"}

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT
                COUNT(*)                                                   AS total,
                COUNT(*) FILTER (WHERE decision = 'deny')                  AS violations,
                PERCENTILE_CONT(0.99) WITHIN GROUP (ORDER BY latency_ms)   AS latency_p99,
                MAX(timestamp)                                             AS last_seen
            FROM audit_events
            WHERE agent_id = $1
            """,
            agent_id,
        )

    if row is None or row["total"] == 0:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found")

    total = row["total"]
    violations = row["violations"]
    latency_p99 = float(row["latency_p99"] or 0)
    last_seen = row["last_seen"]

    violation_rate = violations / total if total > 0 else 0.0

    days_stale = 0.0
    if last_seen:
        from datetime import UTC, datetime
        now = datetime.now(UTC)
        last_dt = last_seen if last_seen.tzinfo else last_seen.replace(tzinfo=UTC)
        days_stale = max(0.0, (now - last_dt).total_seconds() / 86400)

    score = 100.0
    score -= min(violation_rate * 40, 40.0)
    score -= min(latency_p99 / 100, 30.0)
    score -= min(days_stale / 7 * 30, 30.0)
    score = max(0.0, min(100.0, score))

    return {
        "agent_id": agent_id,
        "score": round(score, 1),
        "components": {
            "violation_rate": round(violation_rate, 4),
            "latency_p99_ms": round(latency_p99, 1),
            "days_since_last_seen": round(days_stale, 1),
        },
    }


@router.get("/agents/{agent_id}/stats", dependencies=[_RBAC])
async def get_agent_stats(agent_id: str, request: Request) -> dict:
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"agent_id": agent_id, "stats": {}}

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT
                agent_id,
                COUNT(*)                                         AS total_actions,
                COUNT(*) FILTER (WHERE decision = 'allow')       AS allowed,
                COUNT(*) FILTER (WHERE decision = 'deny')        AS violations,
                COUNT(*) FILTER (WHERE decision = 'redact')      AS redacted,
                AVG(latency_ms)                                  AS avg_latency_ms,
                MAX(latency_ms)                                  AS max_latency_ms,
                MIN(latency_ms)                                  AS min_latency_ms,
                MAX(timestamp)                                   AS last_seen,
                MIN(timestamp)                                   AS first_seen,
                array_agg(DISTINCT department)                   AS departments
            FROM audit_events
            WHERE agent_id = $1
            GROUP BY agent_id
            """,
            agent_id,
        )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found")
    return dict(row)
