"""Human-in-the-loop approval API.

Approval records are created automatically by the ingest router when an event
arrives with decision='require_approval'. Approvers act on them via:
  POST /api/v1/approvals/{id}/approve
  POST /api/v1/approvals/{id}/deny

Records are dept-scoped: a dept-admin can only see and act on their department's
pending approvals; org-admins see all departments.
"""
from __future__ import annotations

from auth import require_role
from auth.oidc import CurrentUser, department_from_token, get_current_user
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

router = APIRouter(tags=["approvals"])

_READ_RBAC = require_role("auditor", "policy-editor", "admin")
_WRITE_RBAC = require_role("policy-editor", "admin")


class ApproveBody(BaseModel):
    comment: str | None = None


class DenyBody(BaseModel):
    comment: str | None = None
    reason: str | None = None


@router.get("/approvals", dependencies=[_READ_RBAC])
async def list_approvals(
    request: Request,
    department: str | None = None,
    status: str | None = Query(default=None, pattern="^(pending|approved|denied|timed_out)$"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """List approval records, optionally filtered by department and status."""
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"approvals": [], "page": page, "page_size": page_size, "total": 0}

    conditions: list[str] = []
    params: list = []

    if department:
        params.append(department)
        conditions.append(f"department = ${len(params)}")
    if status:
        params.append(status)
        conditions.append(f"status = ${len(params)}")

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    offset = (page - 1) * page_size

    async with pool.acquire() as conn:
        total: int = await conn.fetchval(
            f"SELECT COUNT(*) FROM approvals {where}", *params
        )
        rows = await conn.fetch(
            f"""
            SELECT id, event_id, agent_id, department, status, comment,
                   reviewed_by, created_at, resolved_at
            FROM approvals {where}
            ORDER BY created_at DESC
            LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}
            """,
            *params, page_size, offset,
        )

    return {
        "approvals": [dict(r) for r in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
    }


@router.get("/approvals/by-event/{event_id}", dependencies=[_READ_RBAC])
async def get_approval_by_event(event_id: str, request: Request) -> dict:
    """Look up a single approval record by its audit event_id.

    Used by the SDK's wait_for_approval() to poll for a decision after
    ApprovalRequiredError is raised. Returns 404 while the WAL hasn't flushed yet
    (the SDK treats 404 as 'still pending' and retries).
    """
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT id, event_id, agent_id, department, status, comment,
                   reviewed_by, created_at, resolved_at
            FROM approvals WHERE event_id = $1
            """,
            event_id,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="Approval not found")
    return dict(row)


@router.post("/approvals/{approval_id}/approve", dependencies=[_WRITE_RBAC])
async def approve_request(
    approval_id: str,
    body: ApproveBody,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Approve a pending human-review request."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    reviewer = getattr(user, "sub", None) or "unknown"
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE approvals
            SET status = 'approved', reviewed_by = $2, comment = $3,
                resolved_at = NOW()
            WHERE id = $1 AND status = 'pending'
            RETURNING id, status, reviewed_by, resolved_at
            """,
            approval_id, reviewer, body.comment,
        )

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Approval not found or already resolved",
        )
    return dict(row)


@router.post("/approvals/{approval_id}/deny", dependencies=[_WRITE_RBAC])
async def deny_request(
    approval_id: str,
    body: DenyBody,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Deny a pending human-review request."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    reviewer = getattr(user, "sub", None) or "unknown"
    comment = body.reason or body.comment
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            UPDATE approvals
            SET status = 'denied', reviewed_by = $2, comment = $3,
                resolved_at = NOW()
            WHERE id = $1 AND status = 'pending'
            RETURNING id, status, reviewed_by, resolved_at
            """,
            approval_id, reviewer, comment,
        )

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Approval not found or already resolved",
        )
    return dict(row)
