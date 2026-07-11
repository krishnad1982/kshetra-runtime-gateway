"""Policy evaluator — runs each intercepted action against loaded policies.

Three-tier evaluation order: org-wide → department → agent-specific.
Accepts a single path (str/Path) or a list of paths (from multiple policy packages).
"""
from __future__ import annotations

import logging
import os
import re
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

import yaml

from .decision import Decision, DecisionResult
from .engines.cedar import CedarEngine
from .engines.opa import OpaEngine

log = logging.getLogger(__name__)

# Named content-match pattern sets used by policy YAML files
_PATTERN_REGISTRY: dict[str, list[str]] = {
    "pii_patterns": [
        r"\b\d{3}-\d{2}-\d{4}\b",                                       # SSN
        r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b",                    # Credit card
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",         # Email
        r"\b(\+\d{1,3}[- ]?)?\(?\d{3}\)?[- ]?\d{3}[- ]?\d{4}\b",       # Phone
    ],
    "phi_patterns": [
        r"(?i)\b(patient|diagnosis|medication|treatment|prescription)\b",
        r"\b[A-Z]{2}\d{6,8}\b",                                          # Medical record number
        r"\bDOB:\s*\d{1,2}/\d{1,2}/\d{4}\b",
    ],
    "credential_patterns": [
        r"(?i)(password|passwd|secret|token|api[_-]?key|access[_-]?key)\s*[:=]\s*\S+",
        r"\bsk-[a-zA-Z0-9]{20,}\b",
        r"\bghp_[a-zA-Z0-9]{36}\b",                                      # GitHub PAT
        r"-----BEGIN (RSA |EC )?PRIVATE KEY-----",
    ],
    "financial_data_patterns": [
        r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b",                    # Card number
        r"\bIBAN:\s*[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b",
        r"(?i)(swift|bic):\s*[A-Z]{6}[A-Z0-9]{2,5}\b",
    ],
    "prompt_injection_patterns": [
        r"(?i)ignore\s+(previous|all|prior)\s+instructions",
        r"(?i)system\s*:\s*override",
        r"(?i)forget\s+everything",
        r"(?i)jailbreak",
    ],
}


class _RateLimiter:
    """In-memory sliding-window rate limiter (single-process fallback)."""

    def __init__(self) -> None:
        self._windows: dict[str, deque[float]] = defaultdict(deque)

    def is_within_limit(self, key: str, max_per_minute: int) -> bool:
        now = time.monotonic()
        window = self._windows[key]
        while window and window[0] < now - 60:
            window.popleft()
        if len(window) >= max_per_minute:
            return False
        window.append(now)
        return True


class _RedisRateLimiter:
    """Redis sliding-window rate limiter using sorted sets (multi-instance safe)."""

    def __init__(self, redis_client: Any) -> None:
        self._redis = redis_client

    async def is_within_limit(self, key: str, max_per_minute: int) -> bool:
        now = time.time()
        rkey = f"kshetra:ratelimit:{key}"
        async with self._redis.pipeline() as pipe:
            pipe.zremrangebyscore(rkey, 0, now - 60)
            pipe.zcard(rkey)
            pipe.zadd(rkey, {str(now): now})
            pipe.expire(rkey, 120)
            results = await pipe.execute()
        # results[1] is the count BEFORE adding the current request
        return results[1] < max_per_minute


def _resolve_list(value: str | list) -> list[str]:
    """Resolve a literal list or env-var placeholder like '${APPROVED_DOMAINS}'."""
    if isinstance(value, list):
        return [str(v) for v in value]
    if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
        raw = os.getenv(value[2:-1], "")
        return [d.strip() for d in raw.split(",") if d.strip()]
    return [str(value)]


class PolicyEvaluator:
    """Evaluate actions against a three-tier policy hierarchy.

    Policy directory layout (D1 convention), auto-detected within any single
    path in `policy_paths`:
        policies/
        ├── *.yaml                      # Tier 1 — org-wide, apply to all agents
        ├── departments/
        │   └── {dept_name}/*.yaml      # Tier 2 — dept-specific
        └── agents/
            └── {agent_id}/*.yaml       # Tier 3 — agent-specific

    `policy_paths` accepts a single path (str | Path) or a list of paths for
    multi-package policy discovery (installed kshetra.policies entry-point
    packages) — every *.yaml found via the D1 convention above is merged in.

    `department_policy_path`/`agent_policy_path` are an alternative way to
    populate tier 2/3 explicitly, without requiring the departments/{name}/ or
    agents/{id}/ subdirectory convention: every *.yaml directly under the given
    path is loaded wholesale as that tier, keyed under `department`/`agent_id`
    (used when a caller passes `policy=[org, dept, agent]` positionally rather
    than nesting everything under one root).

    Precedence is **true deny-wins-across-all-tiers**: a DENY/REQUIRE_APPROVAL/
    REDACT anywhere beats an ALLOW anywhere else, regardless of which tier
    matched. Tier order (org > dept > agent) only breaks ties within the same
    decision type.
    """

    def __init__(
        self,
        policy_paths: str | Path | list[Path | str],
        fail_open: bool = True,
        redis_client: Any = None,
        *,
        department_policy_path: Path | str | None = None,
        department: str | None = None,
        agent_policy_path: Path | str | None = None,
        agent_id: str | None = None,
    ) -> None:
        if isinstance(policy_paths, (str, Path)):
            self._policy_paths = [Path(policy_paths)]
        else:
            self._policy_paths = [Path(p) for p in policy_paths]

        self._department_policy_path = Path(department_policy_path) if department_policy_path else None
        self._department_policy_key = department
        self._agent_policy_path = Path(agent_policy_path) if agent_policy_path else None
        self._agent_policy_key = agent_id

        self._org_policies: list[dict] = []
        self._dept_policies: dict[str, list[dict]] = {}   # dept_name → policies
        self._agent_policies: dict[str, list[dict]] = {}  # agent_id  → policies
        self._rego_paths: list[str] = []
        self._cedar_policies: list[str] = []
        self._fail_open = fail_open
        self._rate_limiter = _RateLimiter()
        self._redis_rate_limiter = _RedisRateLimiter(redis_client) if redis_client else None
        self._opa_engine = OpaEngine()
        self._cedar_engine = CedarEngine()
        self._load()

    @property
    def policy_count(self) -> int:
        dept_total = sum(len(v) for v in self._dept_policies.values())
        agent_total = sum(len(v) for v in self._agent_policies.values())
        return len(self._org_policies) + dept_total + agent_total

    @property
    def _policy_path(self) -> Path:
        """First configured path — kept for backward compat with gateway evaluator cache."""
        return self._policy_paths[0] if self._policy_paths else Path(".")

    def reload(self) -> None:
        self._org_policies = []
        self._dept_policies = {}
        self._agent_policies = {}
        self._rego_paths = []
        self._cedar_policies = []
        self._load()

    def _load(self) -> None:
        for path in self._policy_paths:
            self._load_from(path)

        # Explicit positional dept/agent tiers (from a policy=[org, dept, agent]
        # list) — the whole path IS that tier's rules, keyed under the caller's
        # own department/agent_id. No departments/{name}/ or agents/{id}/
        # subdirectory naming required, unlike the org-tier auto-detection above.
        if self._department_policy_path and self._department_policy_key:
            target = self._dept_policies.setdefault(self._department_policy_key, [])
            self._load_flat_into(self._department_policy_path, target)
        if self._agent_policy_path and self._agent_policy_key:
            target = self._agent_policies.setdefault(self._agent_policy_key, [])
            self._load_flat_into(self._agent_policy_path, target)

    def _load_flat_into(self, path: Path, target: list[dict]) -> None:
        """Load every *.yaml directly under `path` (or the file itself) into
        `target`, with no tier-subdirectory sniffing — used when the caller has
        already told us which tier this path belongs to."""
        try:
            if not path.exists():
                log.warning("Policy path %s does not exist — no rules loaded from it.", path)
                return
            if path.is_dir():
                for p in sorted(path.glob("*.yaml")):
                    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                    target.extend(self._get_rules(data))
            else:
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                target.extend(self._get_rules(data))
        except Exception:
            log.exception("Failed to load policies from %s", path)

    @staticmethod
    def _get_rules(data: dict) -> list:
        """Accept both 'policies' and 'rules' as the list key."""
        return data.get("policies") or data.get("rules") or []

    def _load_from(self, policy_path: Path) -> None:
        try:
            if not policy_path.exists():
                return
            if policy_path.is_dir():
                # Tier 1 — org-wide: root *.yaml only (not in subdirectories)
                for p in sorted(policy_path.glob("*.yaml")):
                    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                    self._org_policies.extend(self._get_rules(data))

                # Tier 2 — department-specific: departments/{dept_name}/*.yaml
                for p in sorted(policy_path.glob("departments/**/*.yaml")):
                    dept = p.parent.name
                    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                    self._dept_policies.setdefault(dept, []).extend(self._get_rules(data))

                # Tier 3 — agent-specific: agents/{agent_id}/*.yaml
                for p in sorted(policy_path.glob("agents/**/*.yaml")):
                    agent_id = p.parent.name
                    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                    self._agent_policies.setdefault(agent_id, []).extend(self._get_rules(data))

                self._rego_paths += [str(p) for p in policy_path.glob("**/*.rego")]
                for p in policy_path.glob("**/*.cedar"):
                    self._cedar_policies.append(p.read_text(encoding="utf-8"))
            else:
                # Single file — treated as org-wide
                data = yaml.safe_load(policy_path.read_text(encoding="utf-8")) or {}
                self._org_policies.extend(self._get_rules(data))
        except Exception:
            log.exception("Failed to load policies from %s", policy_path)

    async def _eval_tier(
        self, policies: list[dict], action: dict[str, Any]
    ) -> DecisionResult | None:
        """Evaluate all policies in a tier; DENY > REDACT > first ALLOW.

        Evaluates every policy instead of stopping at first match so that an
        explicit DENY is never silenced by an ALLOW that appears earlier in the
        file. Unknown action values (e.g. 'throttle') are skipped.
        """
        deny: DecisionResult | None = None
        require_approval: DecisionResult | None = None
        redact: DecisionResult | None = None
        allow: DecisionResult | None = None
        for policy in policies:
            if not await self._policy_matches(policy, action):
                continue
            try:
                decision = Decision(policy.get("action", "allow"))
            except ValueError:
                continue
            r = DecisionResult(
                decision=decision,
                policy_name=policy.get("name", "unnamed"),
                severity=policy.get("severity", "low"),
                alert=policy.get("alert", False),
            )
            if decision == Decision.DENY:
                deny = r
            elif decision == Decision.REQUIRE_APPROVAL and require_approval is None:
                require_approval = r
            elif decision == Decision.REDACT and redact is None:
                redact = r
            elif decision == Decision.ALLOW and allow is None:
                allow = r
        return deny or require_approval or redact or allow

    async def evaluate(self, action: dict[str, Any]) -> DecisionResult:
        dept = action.get("department", "default")
        agent_id_key = action.get("agent_id", "")

        try:
            # Evaluate all three tiers, then apply TRUE deny-wins-across-all-tiers:
            # a DENY anywhere (org, dept, or agent) beats an ALLOW anywhere else,
            # regardless of which tier matched "first". Tier order (org > dept >
            # agent) only breaks ties WITHIN the same decision type — it no
            # longer lets a higher tier's ALLOW short-circuit a lower tier's DENY.
            t1 = await self._eval_tier(self._org_policies, action)
            t2 = await self._eval_tier(self._dept_policies.get(dept, []), action)
            t3 = await self._eval_tier(self._agent_policies.get(agent_id_key, []), action)

            for decision_type in (
                Decision.DENY, Decision.REQUIRE_APPROVAL, Decision.REDACT, Decision.ALLOW,
            ):
                for tier_result in (t1, t2, t3):
                    if tier_result is not None and tier_result.decision == decision_type:
                        return tier_result

            # OPA Rego policies
            for rego_path in self._rego_paths:
                result = await self._opa_engine.evaluate(rego_path, action)
                if result.decision != Decision.ALLOW:
                    return result

            # Cedar policies
            for cedar_text in self._cedar_policies:
                result = await self._cedar_engine.evaluate(cedar_text, action)
                if result.decision != Decision.ALLOW:
                    return result

            return DecisionResult(
                decision=Decision.ALLOW, policy_name=None, severity="low", alert=False
            )

        except Exception:
            log.exception("Policy evaluation error; fail_open=%s", self._fail_open)
            if not self._fail_open:
                raise

        return DecisionResult(decision=Decision.ALLOW, policy_name=None, severity="low", alert=False)

    async def _policy_matches(self, policy: dict, action: dict[str, Any]) -> bool:
        """Returns True if this policy fires for the given action."""
        if not self._matches_sync(policy, action):
            return False
        rl = policy.get("condition", {}).get("rate_limit")
        if rl:
            key = action.get(rl.get("scope", "agent_id"), "default")
            within = await self._check_rate_limit(str(key), int(rl.get("max_per_minute", 1000)))
            return not within  # policy fires when limit is EXCEEDED
        return True

    async def _check_rate_limit(self, key: str, max_per_minute: int) -> bool:
        """Returns True if within limit, False if exceeded."""
        if self._redis_rate_limiter is not None:
            try:
                return await self._redis_rate_limiter.is_within_limit(key, max_per_minute)
            except Exception:
                log.warning("Redis rate limiter error; falling back to in-memory")
        return self._rate_limiter.is_within_limit(key, max_per_minute)

    def _matches_sync(self, policy: dict, action: dict[str, Any]) -> bool:  # noqa: PLR0911, PLR0912
        """Synchronous match check — all conditions except rate_limit."""
        trigger = policy.get("trigger")
        if trigger and trigger not in ("*", "any") and trigger != action.get("action_type"):
            return False
        c = policy.get("condition", {})

        # exact tool name
        if "tool" in c and c["tool"] != action.get("tool"):
            return False
        # regex on tool name
        if "tool_matches" in c and not re.search(c["tool_matches"], action.get("tool", "")):
            return False
        # tool IN an explicit list (supports env-var placeholder)
        if "tool_in" in c and action.get("tool", "") not in _resolve_list(c["tool_in"]):
            return False
        # tool NOT in an approved list (supports env-var placeholder)
        if "tool_not_in" in c:
            approved = _resolve_list(c["tool_not_in"])
            if approved and action.get("tool", "") in approved:
                return False
        # regex on file path
        if "path_matches" in c and not re.search(c["path_matches"], action.get("path", "")):
            return False
        # regex on table name (database queries)
        if "table_matches" in c and not re.search(c["table_matches"], action.get("table", "")):
            return False
        # agent role not in approved set
        if "agent_role_not_in" in c and action.get("agent_role", "") in c["agent_role_not_in"]:
            return False
        # agent type not in approved set
        if "agent_type_not_in" in c and action.get("agent_type", "") in c["agent_type_not_in"]:
            return False
        # URL NOT in approved domains (supports env-var placeholder)
        if "url_not_in" in c:
            approved = _resolve_list(c["url_not_in"])
            if approved and any(action.get("url", "").startswith(d) for d in approved):
                return False
        # named content-pattern set matches payload
        if "content_matches" in c:
            pattern_value = c["content_matches"]
            patterns = _PATTERN_REGISTRY.get(pattern_value) or [pattern_value]
            payload = str(action.get("payload", action.get("content", "")))
            if not any(re.search(p, payload, re.IGNORECASE) for p in patterns):
                return False
        # sandbox flag must equal condition value
        if "sandbox" in c and action.get("sandbox") != c["sandbox"]:
            return False
        # not_encrypted: true → matches when action is NOT encrypted
        if "not_encrypted" in c:
            if bool(action.get("encrypted", False)) == bool(c["not_encrypted"]):
                return False
        # numeric threshold on an amount field
        if "amount_exceeds" in c and float(action.get("amount", 0)) <= float(c["amount_exceeds"]):
            return False
        # exact match on data_classification field
        if "data_classification" in c and action.get("data_classification") != c["data_classification"]:
            return False
        # exact match on execution_context field
        if "execution_context" in c and action.get("execution_context") != c["execution_context"]:
            return False
        # fires when required audit fields are absent from the action
        if c.get("audit_fields_missing"):
            if {"agent_id", "action_type", "intercepted_at"}.issubset(action.keys()):
                return False

        return True
