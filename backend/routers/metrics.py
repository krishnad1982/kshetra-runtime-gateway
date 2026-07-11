from __future__ import annotations

from auth import require_role
from auth.oidc import CurrentUser, department_from_token, get_current_user
from fastapi import APIRouter, Depends, Query, Request

router = APIRouter(tags=["metrics"])

_RBAC = require_role("auditor", "policy-editor", "admin")


@router.get("/metrics/summary", dependencies=[_RBAC])
async def metrics_summary(
    request: Request,
    department: str | None = None,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {
            "total_events": 0, "allow": 0, "deny": 0, "redact": 0,
            "violations_today": 0, "active_agents": 0,
        }

    conditions: list[str] = []
    params: list = []
    if department:
        params.append(department)
        conditions.append(f"department = ${len(params)}")

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            f"""
            SELECT
                COUNT(*)                                                     AS total_events,
                COUNT(*) FILTER (WHERE decision = 'allow')                   AS allow,
                COUNT(*) FILTER (WHERE decision = 'deny')                    AS deny,
                COUNT(*) FILTER (WHERE decision = 'redact')                  AS redact,
                COUNT(*) FILTER (WHERE decision = 'deny'
                                 AND timestamp >= NOW() - INTERVAL '1 day')  AS violations_today,
                COUNT(DISTINCT agent_id)                                     AS active_agents
            FROM audit_events {where}
            """,
            *params,
        )
    return dict(row)


@router.get("/metrics/trend", dependencies=[_RBAC])
async def metrics_trend(
    request: Request,
    days: int = Query(default=7, ge=1, le=90),
    department: str | None = None,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"trend": []}

    dept_clause = ""
    params: list = [str(days)]
    if department:
        params.append(department)
        dept_clause = f"AND department = ${len(params)}"

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT
                date_trunc('day', timestamp AT TIME ZONE 'UTC')::date AS day,
                COUNT(*)                                               AS total,
                COUNT(*) FILTER (WHERE decision = 'deny')             AS violations
            FROM audit_events
            WHERE timestamp >= NOW() - ($1 || ' days')::INTERVAL
            {dept_clause}
            GROUP BY 1
            ORDER BY 1
            """,
            *params,
        )
    return {
        "trend": [
            {"date": str(r["day"]), "total": r["total"], "violations": r["violations"]}
            for r in rows
        ]
    }
