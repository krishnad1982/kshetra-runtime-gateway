from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Any

import yaml
from auth import require_role
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

router = APIRouter(tags=["policies"])

_SAFE_ID = re.compile(r"^[a-z0-9_-]+$")
_PROTECTED = {"baseline"}

_READ_RBAC = require_role("read-only", "auditor", "policy-editor", "admin")
_WRITE_RBAC = require_role("policy-editor", "admin")


def _policy_dir() -> Path:
    return Path(os.getenv("POLICY_PATH", "./policies"))


def _policy_path(policy_id: str) -> Path:
    return _policy_dir() / f"{policy_id}.yaml"


def _load_all() -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    base = _policy_dir()
    if not base.exists():
        return result
    for path in sorted(base.glob("**/*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for policy in data.get("policies", []):
            result.append({**policy, "file_id": path.stem})
    return result


@router.get("/policies", dependencies=[_READ_RBAC])
async def list_policies(request: Request) -> dict:
    return {"policies": _load_all()}


class PolicyFileIn(BaseModel):
    id: str
    content: dict[str, Any]


@router.post("/policies", status_code=201, dependencies=[_WRITE_RBAC])
async def create_policy(body: PolicyFileIn) -> dict:
    if not _SAFE_ID.match(body.id):
        raise HTTPException(status_code=422, detail="Policy id must match ^[a-z0-9_-]+$")
    path = _policy_path(body.id)
    if path.exists():
        raise HTTPException(status_code=409, detail=f"Policy '{body.id}' already exists")
    _validate_content(body.content)
    _atomic_write(path, body.content)
    return {"id": body.id, "created": True}


@router.put("/policies/{policy_id}", dependencies=[_WRITE_RBAC])
async def update_policy(policy_id: str, body: PolicyFileIn) -> dict:
    path = _policy_path(policy_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Policy '{policy_id}' not found")
    _validate_content(body.content)
    _atomic_write(path, body.content)
    return {"id": policy_id, "updated": True}


@router.delete("/policies/{policy_id}", status_code=204, dependencies=[_WRITE_RBAC])
async def delete_policy(policy_id: str) -> None:
    if policy_id in _PROTECTED:
        raise HTTPException(status_code=403, detail=f"Policy '{policy_id}' is protected")
    path = _policy_path(policy_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Policy '{policy_id}' not found")
    path.unlink()


def _validate_content(content: dict[str, Any]) -> None:
    if "policies" not in content or not isinstance(content["policies"], list):
        raise HTTPException(
            status_code=422,
            detail="Policy content must have a 'policies' list at the top level",
        )


def _atomic_write(path: Path, content: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".yaml.tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            yaml.dump(content, f, default_flow_style=False, allow_unicode=True)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
