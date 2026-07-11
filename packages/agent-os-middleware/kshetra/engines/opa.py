"""OPA Rego policy engine — evaluates .rego policies via the OPA binary."""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
from typing import Any

from ..decision import Decision, DecisionResult

log = logging.getLogger(__name__)


class OpaEngine:
    """Evaluates OPA Rego policies. Requires the `opa` binary on PATH.

    Install: https://www.openpolicyagent.org/docs/latest/#1-download-opa

    Policy contract — each .rego file must define::

        package policy

        default decision = {"decision": "allow", "severity": "low", "alert": false}

        decision = {"decision": "deny", "severity": "high", "alert": true, "policy_name": "my-rule"} {
            # ... conditions ...
        }
    """

    def __init__(self) -> None:
        self._available = shutil.which("opa") is not None
        if not self._available:
            log.warning(
                "OPA binary not found on PATH — Rego policies will not be evaluated. "
                "Install OPA to enable advanced rule support."
            )

    @property
    def available(self) -> bool:
        return self._available

    async def evaluate(self, rego_path: str, action: dict[str, Any]) -> DecisionResult:
        if not self._available:
            log.debug("OPA unavailable; allowing action through")
            return DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False)

        try:
            proc = await asyncio.create_subprocess_exec(
                "opa", "eval",
                "--data", rego_path,
                "-I",
                "--format", "json",
                "data.policy.decision",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(json.dumps(action).encode()),
                timeout=5.0,
            )
        except FileNotFoundError:
            log.error("OPA binary not found when executing")
            return DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False)
        except TimeoutError:
            log.error("OPA evaluation timed out for %s", rego_path)
            return DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False)
        except Exception:
            log.exception("OPA subprocess error for %s", rego_path)
            return DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False)

        if proc.returncode != 0:
            log.error("OPA eval returned %d for %s: %s", proc.returncode, rego_path, stderr.decode()[:300])
            return DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False)

        try:
            result = json.loads(stdout)
            value = result["result"][0]["expressions"][0]["value"]
            decision_str = value.get("decision", "allow")
            return DecisionResult(
                decision=Decision(decision_str),
                policy_name=value.get("policy_name", rego_path),
                severity=value.get("severity", "low"),
                alert=bool(value.get("alert", False)),
            )
        except (KeyError, IndexError, ValueError, json.JSONDecodeError) as exc:
            log.warning("OPA result parse failed for %s: %s", rego_path, exc)
            return DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False)
