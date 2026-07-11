"""RBAC — role constants and require_role dependency factory."""
from __future__ import annotations

from fastapi import Depends, HTTPException

from .oidc import CurrentUser, get_current_user

ROLE_ADMIN = "admin"
ROLE_POLICY_EDITOR = "policy-editor"
ROLE_AUDITOR = "auditor"
ROLE_READ_ONLY = "read-only"


def require_role(*required_roles: str):
    """FastAPI dependency factory — pass if the user holds any of the given roles."""

    async def _dep(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not any(r in user.roles for r in required_roles):
            raise HTTPException(
                status_code=403,
                detail=f"Requires one of: {list(required_roles)}. "
                       f"User has: {user.roles}",
            )
        return user

    return Depends(_dep)
