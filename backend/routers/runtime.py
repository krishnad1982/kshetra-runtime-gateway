"""M10 — Agent Runtime: ring assignment, kill switch, kill history."""
from __future__ import annotations

from auth import require_role
from auth.oidc import CurrentUser, get_current_user
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

router = APIRouter(tags=["runtime"])

_READ_RBAC = require_role("auditor", "policy-editor", "admin")
_WRITE_RBAC = require_role("admin")

# Ring levels:
#   0 — trusted/kernel (no restrictions)
#   1 — standard enterprise agent
#   2 — restricted (approval required for sensitive tools)
#   3 — untrusted/sandboxed (deny by default)
#  98 — suspended
#  99 — killed

VALID_RING_LEVELS = {0, 1, 2, 3}
RING_LABELS = {0: "trusted", 1: "standard", 2: "restricted", 3: "sandboxed", 98: "suspended", 99: "killed"}


class AssignRingRequest(BaseModel):
    ring_level: int


class KillSwitchRequest(BaseModel):
    action: str   # kill | suspend | restore
    reason: str | None = None


# ── helpers ───────────────────────────────────────────────────────────────────

async def _get_or_create_identity(conn, agent_id: str) -> dict:
    row = await conn.fetchrow(
        "SELECT agent_id, did, trust_score, ring_level FROM agent_identities WHERE agent_id = $1",
        agent_id,
    )
    if row is None:
        row = await conn.fetchrow(
            """
            INSERT INTO agent_identities (agent_id)
            VALUES ($1)
            ON CONFLICT (agent_id) DO NOTHING
            RETURNING agent_id, did, trust_score, ring_level
            """,
            agent_id,
        )
        if row is None:
            row = await conn.fetchrow(
                "SELECT agent_id, did, trust_score, ring_level FROM agent_identities WHERE agent_id = $1",
                agent_id,
            )
    return dict(row)


# ── endpoints ─────────────────────────────────────────────────────────────────

@router.get("/agents/{agent_id}/ring", dependencies=[_READ_RBAC])
async def get_agent_ring(agent_id: str, request: Request) -> dict:
    """Return the current ring assignment for an agent."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"agent_id": agent_id, "ring_level": 3, "label": "sandboxed", "status": "unavailable"}

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT ring_level FROM agent_identities WHERE agent_id = $1",
            agent_id,
        )

    ring_level = row["ring_level"] if row else 3
    return {
        "agent_id": agent_id,
        "ring_level": ring_level,
        "label": RING_LABELS.get(ring_level, f"ring-{ring_level}"),
        "registered": row is not None,
    }


@router.post("/agents/{agent_id}/ring", dependencies=[_WRITE_RBAC])
async def assign_agent_ring(
    agent_id: str,
    body: AssignRingRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Assign an agent to a ring level (0–3)."""
    if body.ring_level not in VALID_RING_LEVELS:
        raise HTTPException(status_code=422, detail="ring_level must be 0, 1, 2, or 3")

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    async with pool.acquire() as conn:
        await _get_or_create_identity(conn, agent_id)
        row = await conn.fetchrow(
            """
            UPDATE agent_identities SET ring_level = $2
            WHERE agent_id = $1
            RETURNING agent_id, ring_level
            """,
            agent_id, body.ring_level,
        )

    return {
        "agent_id": agent_id,
        "ring_level": row["ring_level"],
        "label": RING_LABELS.get(row["ring_level"], "unknown"),
        "updated_by": getattr(user, "sub", "unknown"),
    }


@router.get("/agents/{agent_id}/kill-switch", dependencies=[_READ_RBAC])
async def get_kill_switch_state(agent_id: str, request: Request) -> dict:
    """Return the current kill-switch state for an agent."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"agent_id": agent_id, "state": "unknown", "status": "unavailable"}

    async with pool.acquire() as conn:
        identity = await conn.fetchrow(
            "SELECT ring_level FROM agent_identities WHERE agent_id = $1",
            agent_id,
        )
        last_event = await conn.fetchrow(
            "SELECT action, reason, triggered_by, created_at "
            "FROM kill_switch_events WHERE agent_id = $1 ORDER BY created_at DESC LIMIT 1",
            agent_id,
        )

    ring_level = identity["ring_level"] if identity else 3
    if ring_level == 99:
        state = "killed"
    elif ring_level == 98:
        state = "suspended"
    else:
        state = "active"

    return {
        "agent_id": agent_id,
        "state": state,
        "ring_level": ring_level,
        "last_event": dict(last_event) if last_event else None,
    }


@router.post("/agents/{agent_id}/kill-switch", dependencies=[_WRITE_RBAC])
async def trigger_kill_switch(
    agent_id: str,
    body: KillSwitchRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Kill, suspend, or restore an agent."""
    if body.action not in ("kill", "suspend", "restore"):
        raise HTTPException(status_code=422, detail="action must be kill | suspend | restore")

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    ring_map = {"kill": 99, "suspend": 98, "restore": 3}
    new_ring = ring_map[body.action]
    triggered_by = getattr(user, "sub", "unknown")

    async with pool.acquire() as conn:
        await _get_or_create_identity(conn, agent_id)
        await conn.execute(
            "UPDATE agent_identities SET ring_level = $2 WHERE agent_id = $1",
            agent_id, new_ring,
        )
        await conn.execute(
            """
            INSERT INTO kill_switch_events (agent_id, action, reason, triggered_by)
            VALUES ($1, $2, $3, $4)
            """,
            agent_id, body.action, body.reason, triggered_by,
        )

    return {
        "agent_id": agent_id,
        "action": body.action,
        "new_ring_level": new_ring,
        "state": "killed" if new_ring == 99 else "suspended" if new_ring == 98 else "active",
        "triggered_by": triggered_by,
    }


@router.get("/agents/{agent_id}/kill-history", dependencies=[_READ_RBAC])
async def get_kill_history(
    agent_id: str,
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict:
    """Full kill-switch event history for an agent."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"events": [], "total": 0, "agent_id": agent_id}

    offset = (page - 1) * page_size
    async with pool.acquire() as conn:
        total = await conn.fetchval(
            "SELECT COUNT(*) FROM kill_switch_events WHERE agent_id = $1",
            agent_id,
        )
        rows = await conn.fetch(
            "SELECT id, action, reason, triggered_by, created_at "
            "FROM kill_switch_events WHERE agent_id = $1 "
            "ORDER BY created_at DESC LIMIT $2 OFFSET $3",
            agent_id, page_size, offset,
        )

    return {
        "events": [dict(r) for r in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "agent_id": agent_id,
    }
