"""GET /api/v1/policy-observatory — read-only policy effectiveness view.

Replaces the CRUD Policy Manager. Data is derived from the audit_events stream —
no policy files live on the server. Shows:
  - Which policies fired and how often
  - Agents covered vs not covered
  - Policy package version drift across agents
  - Coverage gaps (agents with no observed governance)
"""
from __future__ import annotations

from auth import require_role
from auth.oidc import CurrentUser, department_from_token, get_current_user
from fastapi import APIRouter, Depends, Query, Request

router = APIRouter(tags=["policy-observatory"])

_RBAC = require_role("auditor", "policy-editor", "admin")


def _build_where(
    department: str | None,
    agent_id: str | None,
    days: int,
) -> tuple[str, str, list]:
    """Build parameterised WHERE clauses for observatory queries."""
    conds: list[str] = ["timestamp >= NOW() - ($1 || ' days')::INTERVAL"]
    params: list = [str(days)]
    if department:
        params.append(department)
        conds.append(f"department = ${len(params)}")
    if agent_id:
        params.append(agent_id)
        conds.append(f"agent_id = ${len(params)}")
    all_where = "WHERE " + " AND ".join(conds)
    pol_conds = conds + ["policy_matched IS NOT NULL", "policy_matched != 'none'"]
    pol_where = "WHERE " + " AND ".join(pol_conds)
    return all_where, pol_where, params


@router.get("/policy-observatory", dependencies=[_RBAC])
async def policy_observatory(
    request: Request,
    department: str | None = None,
    agent_id: str | None = None,
    days: int = Query(default=7, ge=1, le=90),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Return observed policy effectiveness, coverage, and version drift.

    Data is derived from audit_events — no server-side policy files are read.
    The Policy Observatory is the governance workbench for compliance teams.
    All policy edits happen in agent repos via code review.
    """
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"policies": [], "coverage_gaps": [], "version_drift": [], "agents_total": 0}

    all_where, pol_where, all_params = _build_where(department, agent_id, days)

    async with pool.acquire() as conn:
        # Total agents in scope
        agents_total: int = await conn.fetchval(
            f"SELECT COUNT(DISTINCT agent_id) FROM audit_events {all_where}",
            *all_params,
        )

        # Per-policy stats
        policy_rows = await conn.fetch(
            f"""
            SELECT
                policy_matched                                                      AS name,
                COUNT(*)                                                            AS total_fires,
                COUNT(*) FILTER (WHERE timestamp >= NOW() - INTERVAL '1 day')       AS fires_today,
                COUNT(DISTINCT agent_id)                                            AS agents_with_policy,
                MAX(timestamp)                                                      AS last_fired,
                MAX(decision)                                                       AS decision
            FROM audit_events
            {pol_where}
            GROUP BY policy_matched
            ORDER BY fires_today DESC, total_fires DESC
            """,
            *all_params,
        )

        # Coverage gaps: agents that have events but no policy ever fired for them
        gap_rows = await conn.fetch(
            f"""
            SELECT DISTINCT agent_id, department
            FROM audit_events
            {all_where}
            AND agent_id NOT IN (
                SELECT DISTINCT agent_id FROM audit_events
                {pol_where}
            )
            ORDER BY agent_id
            """,
            *all_params,
        )

        # Version drift: distribution of policy_version strings seen
        drift_rows = await conn.fetch(
            f"""
            SELECT
                COALESCE(policy_version, '(unset)')  AS policy_version,
                COUNT(DISTINCT agent_id)              AS agent_count
            FROM audit_events
            {all_where}
            GROUP BY policy_version
            ORDER BY agent_count DESC
            """,
            *all_params,
        )

    return {
        "agents_total": agents_total,
        "policies": [
            {
                "name": r["name"],
                "total_fires": r["total_fires"],
                "fires_today": r["fires_today"],
                "agents_with_policy": r["agents_with_policy"],
                "agents_total": agents_total,
                "last_fired": str(r["last_fired"]) if r["last_fired"] else None,
                "decision": r["decision"],
                "scope": "observed",
            }
            for r in policy_rows
        ],
        "coverage_gaps": [
            {"agent_id": r["agent_id"], "department": r["department"]}
            for r in gap_rows
        ],
        "version_drift": [
            {"policy_version": r["policy_version"], "agent_count": r["agent_count"]}
            for r in drift_rows
        ],
    }


@router.get("/policy-observatory/coverage", dependencies=[_RBAC])
async def observatory_coverage(
    request: Request,
    department: str | None = None,
    agent_id: str | None = None,
    days: int = Query(default=7, ge=1, le=90),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Which policies are active and how many agents are covered."""
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"agents_total": 0, "policies": []}

    all_where, pol_where, params = _build_where(department, agent_id, days)

    async with pool.acquire() as conn:
        agents_total: int = await conn.fetchval(
            f"SELECT COUNT(DISTINCT agent_id) FROM audit_events {all_where}",
            *params,
        )
        rows = await conn.fetch(
            f"""
            SELECT policy_matched AS name, COUNT(DISTINCT agent_id) AS agents_with_policy
            FROM audit_events {pol_where}
            GROUP BY policy_matched
            ORDER BY agents_with_policy DESC
            """,
            *params,
        )

    return {
        "agents_total": agents_total,
        "policies": [
            {
                "name": r["name"],
                "agents_with_policy": r["agents_with_policy"],
                "agents_total": agents_total,
            }
            for r in rows
        ],
    }


@router.get("/policy-observatory/effectiveness", dependencies=[_RBAC])
async def observatory_effectiveness(
    request: Request,
    department: str | None = None,
    agent_id: str | None = None,
    days: int = Query(default=7, ge=1, le=90),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Policy fire rates, deny rates, and last-seen timestamps."""
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"policies": []}

    _, pol_where, params = _build_where(department, agent_id, days)

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT
                policy_matched                                                      AS name,
                COUNT(*)                                                            AS total_fires,
                COUNT(*) FILTER (WHERE timestamp >= NOW() - INTERVAL '1 day')       AS fires_today,
                COUNT(*) FILTER (WHERE decision = 'deny')                           AS deny_count,
                MAX(timestamp)                                                      AS last_fired
            FROM audit_events
            {pol_where}
            GROUP BY policy_matched
            ORDER BY fires_today DESC, total_fires DESC
            """,
            *params,
        )

    return {
        "policies": [
            {
                "name": r["name"],
                "total_fires": r["total_fires"],
                "fires_today": r["fires_today"],
                "deny_rate": round(r["deny_count"] / r["total_fires"], 4) if r["total_fires"] > 0 else 0.0,
                "last_fired": str(r["last_fired"]) if r["last_fired"] else None,
            }
            for r in rows
        ],
    }


@router.get("/policy-observatory/version-drift", dependencies=[_RBAC])
async def observatory_version_drift(
    request: Request,
    department: str | None = None,
    days: int = Query(default=7, ge=1, le=90),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Distribution of policy package versions observed across agents."""
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"version_drift": []}

    all_where, _, params = _build_where(department, None, days)

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT
                COALESCE(policy_version, '(unset)')  AS policy_version,
                COUNT(DISTINCT agent_id)              AS agent_count
            FROM audit_events
            {all_where}
            GROUP BY policy_version
            ORDER BY agent_count DESC
            """,
            *params,
        )

    return {
        "version_drift": [
            {"policy_version": r["policy_version"], "agent_count": r["agent_count"]}
            for r in rows
        ],
    }


@router.get("/policy-observatory/gaps", dependencies=[_RBAC])
async def observatory_gaps(
    request: Request,
    department: str | None = None,
    days: int = Query(default=7, ge=1, le=90),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Agents with recorded activity but no policy ever fired for them."""
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"coverage_gaps": []}

    all_where, pol_where, params = _build_where(department, None, days)

    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"""
            SELECT DISTINCT agent_id, department
            FROM audit_events
            {all_where}
            AND agent_id NOT IN (
                SELECT DISTINCT agent_id FROM audit_events
                {pol_where}
            )
            ORDER BY agent_id
            """,
            *params,
        )

    return {
        "coverage_gaps": [
            {"agent_id": r["agent_id"], "department": r["department"]}
            for r in rows
        ],
    }
