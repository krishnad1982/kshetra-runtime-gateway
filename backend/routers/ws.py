"""WebSocket endpoint — streams new audit events to connected dashboard clients."""
from __future__ import annotations

import asyncio
import json
import logging
import os

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["websocket"])
log = logging.getLogger(__name__)

STREAM_KEY = "kshetra:audit"


@router.websocket("/ws/events")
async def ws_events(
    websocket: WebSocket,
    token: str | None = Query(default=None),
) -> None:
    oidc_issuer = os.getenv("OIDC_ISSUER", "")
    if oidc_issuer:
        if not token:
            await websocket.accept()
            await websocket.close(code=1008)
            return
        try:
            from auth.oidc import validate_token
            jwks = getattr(websocket.app.state, "jwks", {})
            user = await validate_token(
                token, jwks, oidc_issuer, os.getenv("OIDC_CLIENT_ID", "")
            )
            allowed = {"auditor", "policy-editor", "admin"}
            if not any(r in user.roles for r in allowed):
                await websocket.accept()
                await websocket.close(code=1008)
                return
        except Exception:
            await websocket.accept()
            await websocket.close(code=1008)
            return

    await websocket.accept()

    redis = getattr(websocket.app.state, "redis", None)
    if redis is None:
        await websocket.send_json({"error": "Redis unavailable"})
        await websocket.close()
        return

    last_id = "$"
    disconnect_event = asyncio.Event()

    # AsyncMock (used in tests) returns without yielding, which starves the
    # event loop — the client's websocket.accept message never gets delivered.
    # A concurrent receive task detects the close frame; asyncio.sleep(0) in
    # the loop guarantees at least one yield per iteration so the task can run.
    async def _watch_disconnect() -> None:
        try:
            await websocket.receive()
        except Exception:
            pass
        finally:
            disconnect_event.set()

    watch_task = asyncio.create_task(_watch_disconnect())
    # Yield once so the event loop can deliver websocket.accept to the client
    # and allow _watch_disconnect to start waiting on the receive channel.
    await asyncio.sleep(0)
    try:
        while not disconnect_event.is_set():
            messages = await redis.xread({STREAM_KEY: last_id}, count=10, block=1000)
            # Yield to let the event loop process disconnect frames and deliver
            # pending messages; real Redis already yields (blocks up to 1 s).
            await asyncio.sleep(0)
            for _, entries in (messages or []):
                for msg_id, fields in entries:
                    last_id = msg_id
                    await websocket.send_json(json.loads(fields[b"data"]))
    except WebSocketDisconnect:
        pass
    except Exception:
        log.exception("WebSocket error")
        try:
            await websocket.close(code=1011)
        except Exception:
            pass
    finally:
        watch_task.cancel()
        try:
            await watch_task
        except (asyncio.CancelledError, Exception):
            pass
