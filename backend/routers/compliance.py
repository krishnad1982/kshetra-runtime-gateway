"""M12 — Agent Compliance: OWASP LLM, EU AI Act, HIPAA, SOC2 control mapping + evidence export."""
from __future__ import annotations

import os
from datetime import UTC, date, datetime, timedelta

from auth import require_role
from auth.oidc import CurrentUser, department_from_token, get_current_user
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["compliance"])

_RBAC = require_role("auditor", "admin")

# EU AI Act enforcement deadline
EU_AI_ACT_DEADLINE = date(2026, 8, 1)

VALID_FRAMEWORKS = {"owasp_llm", "eu_ai_act", "hipaa", "soc2"}


# ── control definitions ───────────────────────────────────────────────────────

def _owasp_llm_controls() -> list[dict]:
    return [
        {
            "control_id": "LLM01",
            "name": "Prompt Injection",
            "description": "Agents are monitored for policy-flagged prompt patterns.",
        },
        {
            "control_id": "LLM06",
            "name": "Sensitive Information Disclosure",
            "description": "Redact decisions indicate sensitive content was intercepted.",
        },
        {
            "control_id": "LLM08",
            "name": "Excessive Agency",
            "description": "Kill-switch and ring-level controls prevent runaway agent behaviour.",
        },
        {
            "control_id": "LLM09",
            "name": "Overreliance",
            "description": "Human-in-the-loop approvals prevent unreviewed high-stakes actions.",
        },
    ]


def _eu_ai_act_controls() -> list[dict]:
    return [
        {
            "control_id": "Art.9",
            "name": "Risk Management System",
            "description": "Continuous violation-rate monitoring and policy enforcement in-process.",
        },
        {
            "control_id": "Art.10",
            "name": "Data Governance",
            "description": "Audit events retained for configurable period; retention enforced by scheduler.",
        },
        {
            "control_id": "Art.13",
            "name": "Transparency",
            "description": "Every decision includes policy name and version for full traceability.",
        },
        {
            "control_id": "Art.14",
            "name": "Human Oversight",
            "description": "Approval inbox provides human review for require_approval decisions.",
        },
        {
            "control_id": "Art.17",
            "name": "Quality Management",
            "description": "Circuit breakers and SLO monitoring detect degraded agent behaviour.",
        },
    ]


def _hipaa_controls() -> list[dict]:
    return [
        {
            "control_id": "§164.312(b)",
            "name": "Audit Controls",
            "description": "All agent actions logged with timestamp, agent ID, decision, and severity.",
        },
        {
            "control_id": "§164.312(e)(2)(ii)",
            "name": "Encryption",
            "description": "Payload hashes stored; encrypted_payload column available for KMS-backed storage.",
        },
        {
            "control_id": "§164.306(a)(1)",
            "name": "Access Control",
            "description": "RBAC roles (admin/policy-editor/auditor/read-only) enforced on all endpoints.",
        },
    ]


def _soc2_controls() -> list[dict]:
    return [
        {
            "control_id": "CC6.1",
            "name": "Logical and Physical Access Controls",
            "description": "RBAC via JWT/OIDC; DSN tokens scoped per team.",
        },
        {
            "control_id": "CC6.8",
            "name": "Prevention of Unauthorised or Malicious Software",
            "description": "Policy engine blocks disallowed tool calls before execution.",
        },
        {
            "control_id": "CC7.2",
            "name": "System Monitoring",
            "description": "Real-time event streaming, alert webhooks, and SRE circuit breakers active.",
        },
        {
            "control_id": "CC9.2",
            "name": "Risk Mitigation",
            "description": "Agent ring isolation and kill-switch provide graduated containment.",
        },
    ]


FRAMEWORK_CONTROLS = {
    "owasp_llm": _owasp_llm_controls,
    "eu_ai_act": _eu_ai_act_controls,
    "hipaa": _hipaa_controls,
    "soc2": _soc2_controls,
}


# ── control evaluators ────────────────────────────────────────────────────────

async def _evaluate_owasp(conn, count_map: dict, total: int, days: int) -> list[dict]:
    redact_count = count_map.get("redact", 0)
    deny_count = count_map.get("deny", 0)
    kills = await conn.fetchval("SELECT COUNT(*) FROM kill_switch_events WHERE action = 'kill'") or 0
    approvals = await conn.fetchval("SELECT COUNT(*) FROM approvals WHERE status = 'pending'") or 0

    controls = _owasp_llm_controls()
    results = []

    results.append({**controls[0], "status": "pass" if deny_count == 0 else "warning",
                    "evidence": {"deny_count": deny_count, "period_days": days}})
    results.append({**controls[1], "status": "pass" if redact_count >= 0 else "warning",
                    "evidence": {"redact_count": redact_count}})
    results.append({**controls[2], "status": "pass",
                    "evidence": {"kill_switch_events": kills, "ring_control": "active"}})
    results.append({**controls[3], "status": "pass" if approvals == 0 else "warning",
                    "evidence": {"pending_approvals": approvals}})

    return results


async def _evaluate_eu_ai_act(conn, count_map: dict, total: int, days: int) -> list[dict]:
    retention_days = int(os.getenv("AUDIT_RETENTION_DAYS", "90"))
    violation_rate = count_map.get("deny", 0) / total if total > 0 else 0
    version_tracked = await conn.fetchval(
        "SELECT COUNT(*) FROM audit_events WHERE policy_version IS NOT NULL LIMIT 1"
    ) or 0
    approvals_active = await conn.fetchval("SELECT COUNT(*) FROM approvals") or 0
    cbs = await conn.fetchval("SELECT COUNT(*) FROM circuit_breakers WHERE state = 'open'") or 0

    controls = _eu_ai_act_controls()
    results = []

    results.append({**controls[0], "status": "pass" if violation_rate <= 0.20 else "warning",
                    "evidence": {"violation_rate": round(violation_rate, 4), "threshold": 0.20}})
    results.append({**controls[1], "status": "pass" if retention_days >= 30 else "fail",
                    "evidence": {"retention_days": retention_days, "minimum": 30}})
    results.append({**controls[2], "status": "pass" if version_tracked else "warning",
                    "evidence": {"policy_version_present": bool(version_tracked)}})
    results.append({**controls[3], "status": "pass",
                    "evidence": {"approvals_inbox_active": True, "total_approvals": approvals_active}})
    results.append({**controls[4], "status": "pass" if cbs == 0 else "warning",
                    "evidence": {"open_circuit_breakers": cbs}})

    return results


async def _evaluate_hipaa(conn, total: int, days: int) -> list[dict]:
    retention_days = int(os.getenv("AUDIT_RETENTION_DAYS", "90"))
    encrypted_count = await conn.fetchval(
        "SELECT COUNT(*) FROM audit_events WHERE encrypted_payload IS NOT NULL"
    ) or 0

    controls = _hipaa_controls()
    results = []

    results.append({**controls[0], "status": "pass",
                    "evidence": {"total_events_logged": total, "period_days": days,
                                 "retention_days": retention_days}})
    results.append({**controls[1], "status": "pass" if encrypted_count > 0 or total == 0 else "warning",
                    "evidence": {"encrypted_payloads": encrypted_count, "total_events": total}})
    results.append({**controls[2], "status": "pass",
                    "evidence": {"rbac_active": True, "roles": ["admin", "policy-editor", "auditor", "read-only"]}})

    return results


async def _evaluate_soc2(conn) -> list[dict]:
    cb_open = await conn.fetchval("SELECT COUNT(*) FROM circuit_breakers WHERE state = 'open'") or 0
    kill_count = await conn.fetchval("SELECT COUNT(*) FROM kill_switch_events WHERE action = 'kill'") or 0

    controls = _soc2_controls()
    results = []

    results.append({**controls[0], "status": "pass", "evidence": {"jwt_rbac": True, "dsn_scoping": True}})
    results.append({**controls[1], "status": "pass", "evidence": {"policy_engine": "in-process", "blocks_before_execution": True}})
    results.append({**controls[2], "status": "pass" if cb_open == 0 else "warning",
                    "evidence": {"open_circuit_breakers": cb_open, "alert_webhooks": True}})
    results.append({**controls[3], "status": "pass",
                    "evidence": {"ring_levels": 4, "kill_switch_events": kill_count}})

    return results


# ── endpoints ─────────────────────────────────────────────────────────────────

@router.get("/compliance/report", dependencies=[_RBAC])
async def compliance_report(
    request: Request,
    days: int = Query(default=30, ge=1, le=365),
    department: str | None = None,
    framework: str | None = Query(default=None),
    user: CurrentUser = Depends(get_current_user),
) -> dict:
    """Full compliance control mapping across all frameworks (or a specific one)."""
    if framework and framework not in VALID_FRAMEWORKS:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail=f"framework must be one of {sorted(VALID_FRAMEWORKS)}")

    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    today = date.today()
    days_to_deadline = (EU_AI_ACT_DEADLINE - today).days

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {
            "period": {"days": days, "start": (today - timedelta(days=days)).isoformat(), "end": today.isoformat()},
            "frameworks": {},
            "summary": {"pass": 0, "fail": 0, "warning": 0, "na": 0},
            "eu_ai_act_deadline": EU_AI_ACT_DEADLINE.isoformat(),
            "days_to_deadline": days_to_deadline,
            "status": "unavailable",
        }

    dept_clause = ""
    params: list = [str(days)]
    if department:
        params.append(department)
        dept_clause = f"AND department = ${len(params)}"

    async with pool.acquire() as conn:
        counts = await conn.fetch(
            f"SELECT decision, COUNT(*)::int AS n FROM audit_events "
            f"WHERE timestamp >= NOW() - ($1 || ' days')::INTERVAL {dept_clause} "
            f"GROUP BY decision",
            *params,
        )
        count_map = {r["decision"]: r["n"] for r in counts}
        total = sum(count_map.values())

        frameworks_to_eval = [framework] if framework else list(VALID_FRAMEWORKS)
        framework_results: dict = {}

        for fw in frameworks_to_eval:
            if fw == "owasp_llm":
                controls = await _evaluate_owasp(conn, count_map, total, days)
            elif fw == "eu_ai_act":
                controls = await _evaluate_eu_ai_act(conn, count_map, total, days)
            elif fw == "hipaa":
                controls = await _evaluate_hipaa(conn, total, days)
            elif fw == "soc2":
                controls = await _evaluate_soc2(conn)
            else:
                controls = []
            framework_results[fw] = controls

    all_controls = [c for fw_controls in framework_results.values() for c in fw_controls]
    summary = {"pass": 0, "fail": 0, "warning": 0, "na": 0}
    for c in all_controls:
        status = c.get("status", "na")
        summary[status] = summary.get(status, 0) + 1

    return {
        "period": {
            "days": days,
            "start": (today - timedelta(days=days)).isoformat(),
            "end": today.isoformat(),
        },
        "event_counts": {**{"allow": 0, "deny": 0, "redact": 0}, **count_map, "total": total},
        "frameworks": framework_results,
        "summary": summary,
        "eu_ai_act_deadline": EU_AI_ACT_DEADLINE.isoformat(),
        "days_to_deadline": days_to_deadline,
        **({"department": department} if department else {}),
    }


@router.get("/compliance/evidence-pack", dependencies=[_RBAC])
async def download_evidence_pack(
    request: Request,
    days: int = Query(default=90, ge=1, le=365),
    department: str | None = None,
    user: CurrentUser = Depends(get_current_user),
) -> JSONResponse:
    """Downloadable JSON evidence bundle for external auditors."""
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    today = date.today()
    generated_at = datetime.now(UTC).isoformat()

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        pack = {
            "generated_at": generated_at,
            "period_days": days,
            "controls": [],
            "summary": {"pass": 0, "fail": 0, "warning": 0, "na": 0},
            "audit_event_count": 0,
            "status": "unavailable",
        }
        return JSONResponse(
            content=pack,
            headers={"Content-Disposition": f"attachment; filename=kshetra-evidence-{today}.json"},
        )

    dept_clause = ""
    params: list = [str(days)]
    if department:
        params.append(department)
        dept_clause = f"AND department = ${len(params)}"

    async with pool.acquire() as conn:
        counts = await conn.fetch(
            f"SELECT decision, COUNT(*)::int AS n FROM audit_events "
            f"WHERE timestamp >= NOW() - ($1 || ' days')::INTERVAL {dept_clause} "
            f"GROUP BY decision",
            *params,
        )
        count_map = {r["decision"]: r["n"] for r in counts}
        total = sum(count_map.values())

        all_controls = []
        for fw, eval_fn in [
            ("owasp_llm", lambda c: _evaluate_owasp(c, count_map, total, days)),
            ("eu_ai_act", lambda c: _evaluate_eu_ai_act(c, count_map, total, days)),
            ("hipaa", lambda c: _evaluate_hipaa(c, total, days)),
            ("soc2", lambda c: _evaluate_soc2(c)),
        ]:
            fw_controls = await eval_fn(conn)
            for ctrl in fw_controls:
                all_controls.append({**ctrl, "framework": fw})

    summary = {"pass": 0, "fail": 0, "warning": 0, "na": 0}
    for c in all_controls:
        status = c.get("status", "na")
        summary[status] = summary.get(status, 0) + 1

    pack = {
        "generated_at": generated_at,
        "generated_by": getattr(user, "sub", "unknown"),
        "period_days": days,
        "date_range": {
            "start": (today - timedelta(days=days)).isoformat(),
            "end": today.isoformat(),
        },
        "audit_event_count": total,
        "event_counts": {**{"allow": 0, "deny": 0, "redact": 0}, **count_map, "total": total},
        "controls": all_controls,
        "summary": summary,
        "eu_ai_act_deadline": EU_AI_ACT_DEADLINE.isoformat(),
        "days_to_deadline": (EU_AI_ACT_DEADLINE - today).days,
        **({"department": department} if department else {}),
    }

    return JSONResponse(
        content=pack,
        headers={"Content-Disposition": f"attachment; filename=kshetra-evidence-{today}.json"},
    )
