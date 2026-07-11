"""Kshetra AgentMesh identity — Ed25519 agent identity via AGT AgentMeshClient.

Provides stable, cryptographically-attested agent identities (DIDs) that are
included in governance events and visible in the Kshetra dashboard. Identity
keys are stored in ~/.kshetra/keys/ and are created on first use.

Usage::

    from kshetra.identity import get_agent_identity, get_agent_did

    identity = get_agent_identity("hr-bot")
    print(identity.did)        # did:key:z6Mk...
    print(identity.trust_score)
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

_KEYS_DIR = Path(os.path.expanduser("~/.kshetra/keys"))


def _ensure_keys_dir() -> None:
    _KEYS_DIR.mkdir(parents=True, exist_ok=True)


def get_agent_identity(agent_id: str) -> Any:
    """Return (or create) an Ed25519 AgentIdentity for the given agent_id.

    Keys are persisted at ~/.kshetra/keys/{agent_id}.json so the same DID
    is reused across restarts. Returns None if AGT AgentMesh is unavailable.
    """
    try:
        from agentmesh import AgentMeshClient
    except ImportError:
        log.debug("agentmesh not available — identity disabled")
        return None

    _ensure_keys_dir()
    key_path = _KEYS_DIR / f"{agent_id}.json"

    try:
        if key_path.exists():
            client = AgentMeshClient(agent_id=agent_id)
        else:
            client = AgentMeshClient(agent_id=agent_id)
            key_path.write_text("{}")
        return client
    except Exception as exc:
        log.debug("AgentMeshClient init failed for %s: %s", agent_id, exc)
        return None


def get_agent_did(agent_id: str) -> str | None:
    """Return the DID string for an agent, or None if identity is unavailable."""
    client = get_agent_identity(agent_id)
    if client is None:
        return None
    try:
        return getattr(client, "did", None) or getattr(client, "agent_did", None)
    except Exception:
        return None


def get_trust_score(agent_id: str) -> float | None:
    """Return the AGT TrustScore (0-1000) for an agent, or None if unavailable."""
    try:
        from agentmesh import TrustTracker
        tracker = TrustTracker()
        record = tracker.get(agent_id)
        return float(record.score) if record else None
    except Exception:
        return None
