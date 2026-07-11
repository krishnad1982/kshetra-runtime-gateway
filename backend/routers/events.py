from __future__ import annotations

import csv
import io
import json

from auth.oidc import CurrentUser, department_from_token, get_current_user
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

router = APIRouter(tags=["events"])

_CSV_COLUMNS = [
    "event_id", "timestamp", "agent_id", "agent_type", "action_type",
    "policy_matched", "decision", "severity", "payload_hash", "latency_ms",
    "metadata", "department", "policy_version",
]


def _row_to_dict(row) -> dict:
    d = dict(row)
    if isinstance(d.get("metadata"), str):
        d["metadata"] = json.loads(d["metadata"])
    return d


@router.get("/events", response_model=None)
async def list_events(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    agent_id: str | None = None,
    severity: str | None = None,
    decision: str | None = None,
    department: str | None = None,
    format: str = Query("json", pattern="^(json|csv)$"),
    user: CurrentUser = Depends(get_current_user),
):
    # Enforce department scope from OIDC token
    dept_scope = department_from_token(user)
    if dept_scope is not None:
        department = dept_scope

    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        if format == "csv":
            return StreamingResponse(
                iter([",".join(_CSV_COLUMNS) + "\n"]),
                media_type="text/csv",
                headers={"Content-Disposition": "attachment; filename=audit_events.csv"},
            )
        return {"events": [], "page": page, "page_size": page_size, "total": 0}

    conditions: list[str] = []
    params: list = []

    if agent_id:
        params.append(agent_id)
        conditions.append(f"agent_id = ${len(params)}")
    if severity:
        params.append(severity)
        conditions.append(f"severity = ${len(params)}")
    if decision:
        params.append(decision)
        conditions.append(f"decision = ${len(params)}")
    if department:
        params.append(department)
        conditions.append(f"department = ${len(params)}")

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    offset = (page - 1) * page_size

    async with pool.acquire() as conn:
        total: int = await conn.fetchval(
            f"SELECT COUNT(*) FROM audit_events {where}", *params
        )
        params_page = params + [page_size, offset]
        rows = await conn.fetch(
            f"SELECT * FROM audit_events {where} "
            f"ORDER BY timestamp DESC "
            f"LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}",
            *params_page,
        )

    events = [_row_to_dict(r) for r in rows]

    if format == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=_CSV_COLUMNS)
        writer.writeheader()
        for e in events:
            writer.writerow({k: e.get(k, "") for k in _CSV_COLUMNS})
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=audit_events.csv"},
        )

    return {"events": events, "page": page, "page_size": page_size, "total": total}


@router.get("/events/{event_id}")
async def get_event(event_id: str, request: Request) -> dict:
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"event_id": event_id}

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM audit_events WHERE event_id = $1", event_id
        )
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return _row_to_dict(row)
