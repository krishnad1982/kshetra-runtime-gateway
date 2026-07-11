"""M9 — Agent Mesh: trust-map, trust-score, A2A audit trail, impersonation alerts."""
from __future__ import annotations

from auth import require_role
from auth.oidc import CurrentUser, get_current_user
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

router = APIRouter(tags=["trust-map"])

_READ_RBAC = require_role("auditor", "policy-editor", "admin")
_WRITE_RBAC = require_role("admin")


class RegisterRequest(BaseModel):
    did: str | None = None
    trust_score: float = 1.0
    ring_level: int = 3


class ResolveAlertRequest(BaseModel):
    resolved: bool = True


# ── helpers ──────────────────────────────────────────────────────────────────

async def _upsert_identity(conn, agent_id: str, did: str | None, trust_score: float, ring_level: int) -> dict:
    row = await conn.fetchrow(
        """
        INSERT INTO agent_identities (agent_id, did, trust_score, ring_level)
        VALUES ($1, $2, $3, $4)
        ON CONFLICT (agent_id) DO UPDATE
            SET did = EXCLUDED.did,
                trust_score = EXCLUDED.trust_score,
                ring_level = EXCLUDED.ring_level
        RETURNING agent_id, did, trust_score, ring_level, registered_at
        """,
        agent_id, did, trust_score, ring_level,
    )
    return dict(row)


# ── endpoints ─────────────────────────────────────────────────────────────────

@router.get("/trust-map", dependencies=[_READ_RBAC])
async def get_trust_map(
    request: Request,
    days: int = Query(default=30, ge=1, le=365),
) -> dict:
    """Org-wide agent trust graph: nodes (agents) + edges (A2A calls)."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"nodes": [], "edges": [], "status": "unavailable"}

    async with pool.acquire() as conn:
        identity_rows = await conn.fetch(
            "SELECT agent_id, did, trust_score, ring_level FROM agent_identities ORDER BY agent_id"
        )
        # Also include agents that have events but no identity row yet
        event_agents = await conn.fetch(
            """
            SELECT DISTINCT agent_id FROM audit_events
            WHERE timestamp >= NOW() - ($1 || ' days')::INTERVAL
            """,
            str(days),
        )
        a2a_rows = await conn.fetch(
            """
            SELECT caller_id, callee_id, COUNT(*)::int AS call_count
            FROM a2a_communications
            WHERE timestamp >= NOW() - ($1 || ' days')::INTERVAL
            GROUP BY caller_id, callee_id
            """,
            str(days),
        )

    identity_map = {r["agent_id"]: dict(r) for r in identity_rows}
    all_agent_ids = {r["agent_id"] for r in event_agents} | set(identity_map.keys())

    nodes = []
    for aid in sorted(all_agent_ids):
        identity = identity_map.get(aid)
        nodes.append({
            "id": aid,
            "did": identity["did"] if identity else None,
            "trust_score": identity["trust_score"] if identity else None,
            "ring_level": identity["ring_level"] if identity else 3,
            "registered": identity is not None,
        })

    edges = [
        {"caller": r["caller_id"], "callee": r["callee_id"], "count": r["call_count"]}
        for r in a2a_rows
    ]

    return {"nodes": nodes, "edges": edges, "days": days, "total_agents": len(nodes)}


@router.get("/agents/{agent_id}/trust-score", dependencies=[_READ_RBAC])
async def get_agent_trust_score(agent_id: str, request: Request) -> dict:
    """Return DID + trust score for a specific agent."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"agent_id": agent_id, "status": "unavailable"}

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT agent_id, did, trust_score, ring_level, registered_at "
            "FROM agent_identities WHERE agent_id = $1",
            agent_id,
        )

    if row is None:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' has no registered identity")

    return dict(row)


@router.post("/agents/{agent_id}/register", dependencies=[_WRITE_RBAC])
async def register_agent_identity(
    agent_id: str,
    body: RegisterRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Register or update an agent's identity (DID + trust score + ring assignment)."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    if not (0 <= body.ring_level <= 3):
        raise HTTPException(status_code=422, detail="ring_level must be 0-3")

    async with pool.acquire() as conn:
        result = await _upsert_identity(conn, agent_id, body.did, body.trust_score, body.ring_level)

    return {**result, "registered_by": getattr(user, "sub", "unknown")}


@router.get("/agents/{agent_id}/a2a-log", dependencies=[_READ_RBAC])
async def get_a2a_log(
    agent_id: str,
    request: Request,
    days: int = Query(default=30, ge=1, le=365),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict:
    """A2A communication history for an agent (as caller or callee)."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"communications": [], "total": 0, "agent_id": agent_id}

    offset = (page - 1) * page_size
    async with pool.acquire() as conn:
        total = await conn.fetchval(
            """
            SELECT COUNT(*) FROM a2a_communications
            WHERE (caller_id = $1 OR callee_id = $1)
            AND timestamp >= NOW() - ($2 || ' days')::INTERVAL
            """,
            agent_id, str(days),
        )
        rows = await conn.fetch(
            """
            SELECT id, caller_id, callee_id, action, decision, timestamp
            FROM a2a_communications
            WHERE (caller_id = $1 OR callee_id = $1)
            AND timestamp >= NOW() - ($2 || ' days')::INTERVAL
            ORDER BY timestamp DESC
            LIMIT $3 OFFSET $4
            """,
            agent_id, str(days), page_size, offset,
        )

    return {
        "communications": [dict(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "agent_id": agent_id,
    }


@router.get("/impersonation-alerts", dependencies=[_READ_RBAC])
async def list_impersonation_alerts(
    request: Request,
    resolved: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict:
    """List impersonation alerts across all agents."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"alerts": [], "total": 0}

    conditions = []
    params: list = []

    if resolved is not None:
        params.append(resolved)
        conditions.append(f"resolved = ${len(params)}")

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    offset = (page - 1) * page_size

    async with pool.acquire() as conn:
        total = await conn.fetchval(f"SELECT COUNT(*) FROM impersonation_alerts {where}", *params)
        rows = await conn.fetch(
            f"SELECT id, agent_id, suspected_caller, confidence, resolved, created_at "
            f"FROM impersonation_alerts {where} "
            f"ORDER BY created_at DESC LIMIT ${len(params)+1} OFFSET ${len(params)+2}",
            *params, page_size, offset,
        )

    return {
        "alerts": [dict(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("/impersonation-alerts/{alert_id}/resolve", dependencies=[_WRITE_RBAC])
async def resolve_impersonation_alert(
    alert_id: str,
    request: Request,
) -> dict:
    """Mark an impersonation alert as resolved."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE impersonation_alerts SET resolved = TRUE WHERE id = $1 RETURNING id, resolved",
            alert_id,
        )

    if row is None:
        raise HTTPException(status_code=404, detail="Alert not found")

    return dict(row)
