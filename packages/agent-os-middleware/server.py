"""Agent OS service — governance evaluation endpoint."""
from __future__ import annotations

import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parent.parent / "audit_logger"))

log = logging.getLogger(__name__)

_gateway: Any = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _gateway
    from kshetra.gateway import KshetraGateway

    policy_path = os.getenv("POLICY_PATH", "./policies")
    redis_url = os.getenv("REDIS_URL")
    redis_client = None

    if redis_url:
        try:
            import redis.asyncio as aioredis
            redis_client = await aioredis.from_url(redis_url, decode_responses=False)
            await redis_client.ping()
            log.info("Redis connected at %s", redis_url)
        except Exception:
            log.warning("Redis unavailable — using in-memory event bus", exc_info=True)
            redis_client = None

    _gateway = KshetraGateway(
        policy_path=policy_path,
        redis_client=redis_client,
    )
    await _gateway.start_watching()
    log.info("Governance gateway ready — policy_path=%s", policy_path)

    yield

    _gateway.stop_watching()
    if redis_client:
        await redis_client.aclose()


app = FastAPI(
    title="Kshetra Agent OS",
    description="Governance evaluation service — wrap any agent, enforce any policy.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class EvaluateRequest(BaseModel):
    type: str
    agent_id: str = "unknown"
    agent_type: str = "custom"
    tool: str | None = None
    path: str | None = None
    url: str | None = None
    payload: Any = None
    metadata: dict = {}

    def to_action(self) -> dict:
        d = self.model_dump(exclude_none=True)
        d["action_type"] = d.pop("type")
        return d


class EvaluateResponse(BaseModel):
    decision: str          # allow | deny | redact
    policy: str | None
    severity: str | None
    payload: Any = None    # redacted payload when decision == redact
    latency_ms: float


@app.post("/evaluate", response_model=EvaluateResponse)
async def evaluate(body: EvaluateRequest) -> EvaluateResponse:
    """Evaluate a single agent action against all active policies.

    Returns the governance decision. Raises nothing — deny is communicated
    in the response body so callers don't need exception handling.
    """
    if _gateway is None:
        return EvaluateResponse(
            decision="allow", policy=None, severity=None, latency_ms=0.0
        )

    class _NullAgent:
        async def run(self, action: dict) -> dict:
            return action

    governed = _gateway.wrap(_NullAgent())
    action = body.to_action()

    try:
        result = await governed.execute_action(action)
        return EvaluateResponse(
            decision=result["governance"]["decision"],
            policy=result["governance"]["policy"],
            severity=None,
            payload=result.get("payload"),
            latency_ms=result.get("latency_ms", 0.0),
        )
    except PermissionError as e:
        # Policy returned deny — surface it as a structured response
        policy_name = str(e).replace("Action blocked by policy '", "").rstrip("'")
        return EvaluateResponse(
            decision="deny",
            policy=policy_name,
            severity="high",
            latency_ms=0.0,
        )


@app.get("/policies")
async def list_policies() -> dict:
    """Return all active policies — used by SDK clients to sync at startup."""
    policy_path = Path(os.getenv("POLICY_PATH", "./policies"))
    policies = []
    if policy_path.exists():
        import yaml
        for f in sorted(policy_path.glob("**/*.yaml")):
            data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            for p in data.get("policies", []):
                policies.append({**p, "file_id": f.stem})
    return {"policies": policies}


@app.get("/health")
async def health() -> dict:
    policy_path = Path(os.getenv("POLICY_PATH", "./policies"))
    policy_count = len(list(policy_path.glob("**/*.yaml"))) if policy_path.exists() else 0
    return {
        "status": "ok",
        "service": "kshetra-agent-os",
        "policies_loaded": policy_count,
        "redis": os.getenv("REDIS_URL", "not configured"),
    }
