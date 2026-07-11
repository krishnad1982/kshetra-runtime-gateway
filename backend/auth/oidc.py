"""OIDC token validation — JWKS fetch, JWT decode, CurrentUser model."""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import Header, HTTPException, Request
from jose import JWTError, jwt

log = logging.getLogger(__name__)


@dataclass
class CurrentUser:
    sub: str
    email: str | None
    name: str | None
    roles: list[str] = field(default_factory=list)
    raw_claims: dict[str, Any] = field(default_factory=dict)


async def fetch_jwks(client: httpx.AsyncClient, issuer: str) -> dict:
    discovery = await client.get(f"{issuer}/.well-known/openid-configuration")
    discovery.raise_for_status()
    jwks_uri = discovery.json()["jwks_uri"]
    resp = await client.get(jwks_uri)
    resp.raise_for_status()
    return resp.json()


async def validate_token(
    token: str, jwks: dict, issuer: str, audience: str
) -> CurrentUser:
    try:
        header = jwt.get_unverified_header(token)
    except JWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid token header") from exc

    kid = header.get("kid")
    key = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
    if key is None:
        raise HTTPException(status_code=401, detail="Unknown signing key")

    try:
        options = {"verify_aud": bool(audience)}
        decode_kwargs: dict[str, Any] = {
            "algorithms": ["RS256"],
            "issuer": issuer,
            "options": options,
        }
        if audience:
            decode_kwargs["audience"] = audience
        claims: dict[str, Any] = jwt.decode(token, key, **decode_kwargs)
    except JWTError as exc:
        raise HTTPException(status_code=401, detail=f"Token validation failed: {exc}") from exc

    roles: list[str] = claims.get("roles") or claims.get("groups") or []
    return CurrentUser(
        sub=claims["sub"],
        email=claims.get("email") or claims.get("preferred_username"),
        name=claims.get("name"),
        roles=roles,
        raw_claims=claims,
    )


def department_from_token(user: CurrentUser) -> str | None:
    """Return the department this user is scoped to, or None if they see all (admin).

    Admins see every department. Users with a 'dept:finance' role see only finance.
    In dev mode (OIDC disabled) every user is admin, so this always returns None.
    """
    from .rbac import ROLE_ADMIN
    if ROLE_ADMIN in user.roles:
        return None
    for role in user.roles:
        if role.startswith("dept:"):
            return role[5:]
    return None


async def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
) -> CurrentUser:
    oidc_issuer = os.getenv("OIDC_ISSUER", "")
    if not oidc_issuer:
        return CurrentUser(
            sub="dev", email="dev@local", name="Dev Admin", roles=["admin"]
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    token = authorization.removeprefix("Bearer ")
    jwks = getattr(request.app.state, "jwks", {})
    return await validate_token(
        token, jwks, oidc_issuer, os.getenv("OIDC_CLIENT_ID", "")
    )
