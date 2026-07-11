from __future__ import annotations

from auth import require_role
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, HttpUrl

router = APIRouter(tags=["webhooks"])

_RBAC = require_role("policy-editor", "admin")


class WebhookIn(BaseModel):
    url: HttpUrl
    events: list[str] = ["deny"]


@router.post("/webhooks", status_code=201, dependencies=[_RBAC])
async def register_webhook(body: WebhookIn, request: Request) -> dict:
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"created": True, "url": str(body.url)}

    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            INSERT INTO webhooks (url, events)
            VALUES ($1, $2)
            ON CONFLICT (url) DO UPDATE SET active = TRUE, events = $2
            RETURNING webhook_id, url, events, created_at
            """,
            str(body.url), body.events,
        )
    result = dict(row)
    dispatcher = getattr(request.app.state, "webhook_dispatcher", None)
    if dispatcher:
        await dispatcher.load_from_db(pool)
    return result


@router.get("/webhooks", dependencies=[_RBAC])
async def list_webhooks(request: Request) -> dict:
    pool = getattr(request.app.state, "pg_pool", None)
    if pool is None:
        return {"webhooks": []}
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT webhook_id, url, events, created_at, active FROM webhooks ORDER BY created_at DESC"
        )
    return {"webhooks": [dict(r) for r in rows]}


@router.delete("/webhooks/{webhook_id}", status_code=204, dependencies=[_RBAC])
async def delete_webhook(webhook_id: str, request: Request) -> Response:
    pool = getattr(request.app.state, "pg_pool", None)
    if pool:
        async with pool.acquire() as conn:
            await conn.execute(
                "UPDATE webhooks SET active = FALSE WHERE webhook_id = $1", webhook_id
            )
        dispatcher = getattr(request.app.state, "webhook_dispatcher", None)
        if dispatcher:
            await dispatcher.load_from_db(pool)
    return Response(status_code=204)
