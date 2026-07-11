"""AuditEvent dataclass — the canonical record for every governance decision."""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


@dataclass
class AuditEvent:
    agent_id: str
    agent_type: str
    action_type: str
    policy_matched: str | None
    decision: str
    severity: str
    latency_ms: float
    payload: Any = None
    metadata: dict = field(default_factory=dict)
    alert: bool = False
    department: str = "default"
    policy_version: str | None = None
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )

    @property
    def payload_hash(self) -> str:
        raw = json.dumps(self.payload, default=str, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "agent_id": self.agent_id,
            "agent_type": self.agent_type,
            "action_type": self.action_type,
            "policy_matched": self.policy_matched,
            "decision": self.decision,
            "severity": self.severity,
            "payload_hash": self.payload_hash,
            "latency_ms": self.latency_ms,
            "metadata": self.metadata,
            "alert": self.alert,
            "department": self.department,
            "policy_version": self.policy_version,
        }
