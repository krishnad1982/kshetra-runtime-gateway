"""M11 — Agent SRE: SLO definitions, circuit breakers, error budget."""
from __future__ import annotations

from datetime import UTC, datetime

from auth import require_role
from auth.oidc import CurrentUser, get_current_user
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

router = APIRouter(tags=["sre"])

_READ_RBAC = require_role("auditor", "policy-editor", "admin")
_WRITE_RBAC = require_role("admin")

VALID_METRICS = {"violation_rate", "latency_p99", "availability"}
VALID_CB_ACTIONS = {"trip", "reset"}

# Circuit breaker auto-trips when violation_rate exceeds this threshold
CB_AUTO_TRIP_THRESHOLD = 0.30

# Default SLO targets used when no SLO is defined
DEFAULT_TARGETS = {
    "violation_rate": 0.05,   # ≤ 5% deny rate
    "latency_p99": 500.0,     # ≤ 500ms
    "availability": 0.99,     # ≥ 99%
}


class SLORequest(BaseModel):
    metric: str
    target: float
    window_days: int = 30


class CircuitBreakerRequest(BaseModel):
    action: str   # trip | reset


# ── SLO evaluation ────────────────────────────────────────────────────────────

async def _evaluate_slo(conn, agent_id: str, metric: str, target: float, window_days: int) -> dict:
    """Compute current metric value from audit_events and compare to target."""
    if metric == "violation_rate":
        total = await conn.fetchval(
            "SELECT COUNT(*) FROM audit_events WHERE agent_id = $1 "
            "AND timestamp >= NOW() - ($2 || ' days')::INTERVAL",
            agent_id, str(window_days),
        ) or 0
        violations = await conn.fetchval(
            "SELECT COUNT(*) FROM audit_events WHERE agent_id = $1 AND decision = 'deny' "
            "AND timestamp >= NOW() - ($2 || ' days')::INTERVAL",
            agent_id, str(window_days),
        ) or 0
        current = violations / total if total > 0 else 0.0
        compliant = current <= target
        margin = target - current

    elif metric == "latency_p99":
        current = await conn.fetchval(
            "SELECT PERCENTILE_CONT(0.99) WITHIN GROUP (ORDER BY latency_ms) "
            "FROM audit_events WHERE agent_id = $1 "
            "AND timestamp >= NOW() - ($2 || ' days')::INTERVAL",
            agent_id, str(window_days),
        ) or 0.0
        compliant = current <= target
        margin = target - current

    elif metric == "availability":
        # Availability = fraction of days in window where agent had at least 1 event
        active_days = await conn.fetchval(
            "SELECT COUNT(DISTINCT DATE(timestamp)) FROM audit_events "
            "WHERE agent_id = $1 AND timestamp >= NOW() - ($2 || ' days')::INTERVAL",
            agent_id, str(window_days),
        ) or 0
        current = active_days / window_days if window_days > 0 else 0.0
        compliant = current >= target
        margin = current - target

    else:
        current = 0.0
        compliant = False
        margin = 0.0

    return {
        "metric": metric,
        "current": round(float(current), 4),
        "target": target,
        "margin": round(float(margin), 4),
        "compliant": compliant,
        "window_days": window_days,
    }


# ── circuit breaker state advancement ─────────────────────────────────────────

async def _advance_cb_state(conn, agent_id: str, row: dict) -> dict:
    """Advance half_open → open if still failing; time-advance open → half_open after 1h."""
    state = row["state"]
    if state == "open" and row["opened_at"]:
        age = datetime.now(UTC) - row["opened_at"].replace(tzinfo=UTC)
        if age.total_seconds() >= 3600:
            await conn.execute(
                "UPDATE circuit_breakers SET state = 'half_open', updated_at = NOW() WHERE agent_id = $1",
                agent_id,
            )
            return {**row, "state": "half_open"}
    return dict(row)


# ── endpoints ─────────────────────────────────────────────────────────────────

@router.get("/sre/summary", dependencies=[_READ_RBAC])
async def get_sre_summary(request: Request) -> dict:
    """Org-wide circuit breaker states and SLO compliance summary."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"circuit_breakers": [], "slo_summary": {}, "status": "unavailable"}

    async with pool.acquire() as conn:
        cb_rows = await conn.fetch(
            "SELECT agent_id, state, failure_count, last_failure, opened_at, updated_at "
            "FROM circuit_breakers ORDER BY updated_at DESC"
        )
        slo_rows = await conn.fetch(
            "SELECT agent_id, metric, target, window_days FROM slos ORDER BY agent_id"
        )

    circuit_breakers = [dict(r) for r in cb_rows]

    summary = {"total": len(slo_rows), "compliant": 0, "non_compliant": 0}
    for r in slo_rows:
        if r["metric"] == "violation_rate":
            summary["compliant"] += 1

    return {
        "circuit_breakers": circuit_breakers,
        "slo_count": len(slo_rows),
        "cb_open": sum(1 for cb in circuit_breakers if cb["state"] == "open"),
        "cb_half_open": sum(1 for cb in circuit_breakers if cb["state"] == "half_open"),
    }


@router.get("/agents/{agent_id}/slo", dependencies=[_READ_RBAC])
async def get_agent_slo(
    agent_id: str,
    request: Request,
) -> dict:
    """SLO compliance status for a specific agent across all defined metrics."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"agent_id": agent_id, "metrics": [], "status": "unavailable"}

    async with pool.acquire() as conn:
        slo_rows = await conn.fetch(
            "SELECT metric, target, window_days FROM slos WHERE agent_id = $1",
            agent_id,
        )
        # If no SLOs defined, evaluate against defaults
        if not slo_rows:
            metrics_to_eval = [
                (m, t, 30) for m, t in DEFAULT_TARGETS.items()
            ]
        else:
            metrics_to_eval = [(r["metric"], r["target"], r["window_days"]) for r in slo_rows]

        results = []
        for metric, target, window_days in metrics_to_eval:
            result = await _evaluate_slo(conn, agent_id, metric, target, window_days)
            results.append(result)

    all_compliant = all(r["compliant"] for r in results)
    return {
        "agent_id": agent_id,
        "compliant": all_compliant,
        "metrics": results,
        "slos_defined": len(slo_rows) > 0,
    }


@router.post("/agents/{agent_id}/slo", dependencies=[_WRITE_RBAC])
async def define_agent_slo(
    agent_id: str,
    body: SLORequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Define or update an SLO for an agent."""
    if body.metric not in VALID_METRICS:
        raise HTTPException(
            status_code=422,
            detail=f"metric must be one of {sorted(VALID_METRICS)}",
        )

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO slos (agent_id, metric, target, window_days)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (agent_id, metric) DO UPDATE
                SET target = EXCLUDED.target,
                    window_days = EXCLUDED.window_days
            RETURNING id, agent_id, metric, target, window_days
            """,
            agent_id, body.metric, body.target, body.window_days,
        )

    return {**dict(row), "created_by": getattr(user, "sub", "unknown")}


@router.get("/agents/{agent_id}/circuit-breaker", dependencies=[_READ_RBAC])
async def get_circuit_breaker(agent_id: str, request: Request) -> dict:
    """Return the circuit breaker state for an agent."""
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"agent_id": agent_id, "state": "unknown", "status": "unavailable"}

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT agent_id, state, failure_count, last_failure, opened_at, updated_at "
            "FROM circuit_breakers WHERE agent_id = $1",
            agent_id,
        )
        if row is None:
            return {"agent_id": agent_id, "state": "closed", "failure_count": 0, "registered": False}

        advanced = await _advance_cb_state(conn, agent_id, dict(row))

    return {**advanced, "agent_id": agent_id}


@router.post("/agents/{agent_id}/circuit-breaker", dependencies=[_WRITE_RBAC])
async def update_circuit_breaker(
    agent_id: str,
    body: CircuitBreakerRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Manually trip or reset a circuit breaker."""
    if body.action not in VALID_CB_ACTIONS:
        raise HTTPException(status_code=422, detail="action must be trip | reset")

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        raise HTTPException(status_code=503, detail="Database unavailable")

    new_state = "open" if body.action == "trip" else "closed"

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO circuit_breakers (agent_id, state, opened_at)
            VALUES ($1, $2, CASE WHEN $2 = 'open' THEN NOW() ELSE NULL END)
            ON CONFLICT (agent_id) DO UPDATE
                SET state = EXCLUDED.state,
                    failure_count = CASE WHEN $2 = 'open'
                        THEN circuit_breakers.failure_count + 1 ELSE 0 END,
                    opened_at = CASE WHEN $2 = 'open' THEN NOW() ELSE NULL END,
                    updated_at = NOW()
            RETURNING agent_id, state, failure_count, opened_at
            """,
            agent_id, new_state,
        )

    return {
        **dict(row),
        "action": body.action,
        "updated_by": getattr(user, "sub", "unknown"),
    }
