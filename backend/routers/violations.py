from __future__ import annotations

from auth import require_role
from auth.oidc import CurrentUser, department_from_token, get_current_user
from fastapi import APIRouter, Depends, Query, Request

router = APIRouter(tags=["violations"])

_RBAC = require_role("auditor", "policy-editor", "admin")


@router.get("/violations", dependencies=[_RBAC])
async def list_violations(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    agent_id: str | None = None,
    severity: str | None = None,
    since: str | None = None,
    department: str | None = None,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"violations": [], "page": page, "page_size": page_size, "total": 0}

    conditions = ["decision = 'deny'"]
    params: list = []

    if agent_id:
        params.append(agent_id)
        conditions.append(f"agent_id = ${len(params)}")
    if severity:
        params.append(severity)
        conditions.append(f"severity = ${len(params)}")
    if since:
        params.append(since)
        conditions.append(f"timestamp >= ${len(params)}::timestamptz")
    if department:
        params.append(department)
        conditions.append(f"department = ${len(params)}")

    where = "WHERE " + " AND ".join(conditions)
    offset = (page - 1) * page_size

    async with pool.acquire() as conn:
        total: int = await conn.fetchval(
            f"SELECT COUNT(*) FROM audit_events {where}", *params
        )
        rows = await conn.fetch(
            f"SELECT * FROM audit_events {where} "
            f"ORDER BY timestamp DESC "
            f"LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}",
            *params, page_size, offset,
        )

    return {
        "violations": [dict(r) for r in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
    }
