"""GET /api/v1/departments — department registry."""
from __future__ import annotations

from auth import require_role
from fastapi import APIRouter, HTTPException, Request

router = APIRouter(tags=["departments"])

_RBAC = require_role("auditor", "policy-editor", "admin")


@router.get("/departments", dependencies=[_RBAC])
async def list_departments(request: Request) -> dict:
    """List all departments that have been auto-registered via event ingest."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"departments": []}

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT
                d.id,
                d.name,
                d.created_at,
                COUNT(DISTINCT ae.agent_id)  AS agent_count,
                COUNT(ae.event_id)           AS event_count,
                MAX(ae.timestamp)            AS last_event_at
            FROM departments d
            LEFT JOIN audit_events ae ON ae.department = d.id
            GROUP BY d.id, d.name, d.created_at
            ORDER BY d.created_at DESC
            """
        )
    return {"departments": [dict(r) for r in rows]}


@router.get("/departments/{dept_id}", dependencies=[_RBAC])
async def get_department(dept_id: str, request: Request) -> dict:
    """Return a single department with its agent summary."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    async with pool.acquire() as conn:
        dept = await conn.fetchrow(
            "SELECT id, name, created_at FROM departments WHERE id = $1", dept_id
        )
        if dept is None:
            raise HTTPException(status_code=404, detail=f"Department '{dept_id}' not found")

        agents = await conn.fetch(
            """
            SELECT
                agent_id,
                COUNT(*)                                        AS action_count,
                COUNT(*) FILTER (WHERE decision = 'deny')       AS violation_count,
                AVG(latency_ms)                                 AS avg_latency_ms,
                MAX(timestamp)                                  AS last_seen
            FROM audit_events
            WHERE department = $1
            GROUP BY agent_id
            ORDER BY last_seen DESC
            """,
            dept_id,
        )

    return {
        **dict(dept),
        "agents": [dict(a) for a in agents],
    }
