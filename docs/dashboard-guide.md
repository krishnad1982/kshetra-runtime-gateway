# Dashboard Guide

The Kshetra dashboard runs at http://localhost:3000. It connects to the backend via REST and a live WebSocket stream for real-time event updates.

A dark-mode toggle (moon/sun icon) is in the top-right corner and persists across sessions.

---

## Pages

### Overview (`/`)

The landing page gives an org-level governance summary.

**Summary cards:**
- Total events intercepted
- Decision split — Allow / Deny / Redact / Require Approval
- Violations today
- Active agent count

**Departments table:** Lists every registered department with event count, deny rate, agent count, and last-violation timestamp. Click any row to open the Department detail page. Departments are auto-registered the first time an event arrives from that department.

**Live event stream:** A real-time feed of the last N governance events, powered by the WebSocket. New events appear without a page refresh.

---

### Audit Log (`/audit`)

The full, searchable governance event history.

**Columns:** Timestamp · Agent ID · Department · Action type · Policy matched · Decision · Severity · Latency

**Filters:** Department dropdown · Agent dropdown · Decision (allow/deny/redact/require_approval) · Severity · Date range

**CSV export:** Click "Export" to download a filtered CSV of the current view — useful for compliance audits.

**OTel deep-link:** When `VITE_OTEL_DEEP_LINK_TEMPLATE` is set, each row shows a clickable trace ID that opens the corresponding span in your configured OTel backend (App Insights, Grafana, Datadog).

---

### Policy Observatory (`/observatory`)

A read-only analytics view of policy health across your entire agent fleet. Four tabs:

| Tab | What it shows |
|---|---|
| **Coverage** | Policy × agent matrix — which agents have been evaluated against which policies; agents with no policy ever fired are highlighted |
| **Effectiveness** | Per-policy fire counts, deny rates, and time since last triggered |
| **Version Drift** | Distribution of `policy_version` strings across agents — surfacing agents running a stale policy package |
| **Gaps** | Agents that have activity but have never matched any policy — flagged for immediate attention |

The Gaps tab shows an orange count badge when there are uncovered agents.

All tabs share a department filter and a lookback-days selector (1–90 days).

---

### Agent Health (`/agents`)

Per-agent cards, grouped by department. Each card shows:

- **Governance score pill** — 0–100; green ≥ 80, yellow 60–79, red < 60
- Event count, violation count, average latency
- Agent type and department tags
- Last seen timestamp

Click a card to open the Agent Detail page.

**Score formula:**

```
score = 100
      − min(violation_rate × 40, 40)   # up to −40 for high violation rate
      − min(latency_p99_ms / 100, 30)  # up to −30 for slow p99 latency
      − min(days_since_last_seen × 30/7, 30)  # up to −30 for stale agents
score = clamp(score, 0, 100)
```

---

### Agent Detail (`/agents/:agentId`)

Full event history for a single agent:
- Chronological event list with all columns from the Audit Log
- Per-event OTel deep-link (when `VITE_OTEL_DEEP_LINK_TEMPLATE` is set)
- Stats panel: total / allowed / violations / redacted counts, avg/max/min latency, first and last seen, departments

---

### Department (`/dept/:deptId`)

Department-scoped summary:
- Summary cards scoped to this department
- Per-agent breakdown table: agent ID, event count, violation count, last seen
- Click a row to navigate to Agent Detail

---

### Approvals (`/approvals`)

Human-in-the-loop review queue for agents emitting `require_approval` decisions.

**Default filter:** Pending — shows only unresolved requests. Use the status dropdown to view Approved / Denied history.

**Actions on pending rows:**
- **Approve** — marks approved; optionally add a comment; `reviewed_by` is recorded from your OIDC identity.
- **Deny** — marks denied; optionally add a reason.

A badge on the "Approvals" nav link shows the pending count and refreshes every 30 seconds.

**REST API (for non-dashboard approvers):**

```bash
# Approve
curl -X POST http://localhost:8000/api/v1/approvals/{approval_id}/approve \
  -H "Authorization: Bearer your-token" \
  -H "Content-Type: application/json" \
  -d '{"comment": "Reviewed and approved — low-risk query"}'

# Deny
curl -X POST http://localhost:8000/api/v1/approvals/{approval_id}/deny \
  -H "Authorization: Bearer your-token" \
  -d '{"reason": "Destination is flagged under current travel policy"}'
```

The `approval_id` is included in the webhook payload sent to `KSHETRA_APPROVAL_WEBHOOK_URL`.

---

### Setup Wizard (`/setup`)

First-run wizard for connecting an agent project to this Kshetra instance. Three steps:

1. **Health check** — verifies the backend, postgres, and redis are all reachable.
2. **Generate DSN** — enter a team name to create a scoped API key; the full DSN URL is displayed with a copy-to-clipboard button.
3. **Integrate** — ready-to-paste code snippet:
   ```python
   from kshetra import govern
   agent = govern(your_agent, policy="./policies/")
   ```

---

### Trust Map (`/trust-map`)

Agent identity and communication graph (Phase 2 — Agent Mesh):

- **Agent cards** — DID (decentralised identifier), trust score (0.0–1.0), ring level chip
- **A2A communications table** — inter-agent calls with caller, callee, action, and decision
- **Impersonation alerts panel** — active alerts with confidence score; "Resolve" button marks alerts resolved
- **Register identity** button on each agent card — calls `POST /api/v1/agents/{id}/register`

---

### Runtime Rings (`/runtime`)

Agent runtime controls (Phase 2 — Agent Runtime):

**Ring levels:**

| Level | Label | Meaning |
|---|---|---|
| 0 | Trusted | No restrictions |
| 1 | Standard | Normal enterprise agent |
| 2 | Restricted | Human approval required for sensitive actions |
| 3 | Sandboxed | Deny by default |
| 98 | Suspended | Temporarily halted |
| 99 | Killed | Permanently blocked |

**Kill switch panel:** Select an agent → view kill history → trigger Kill / Suspend / Restore.

Killed agents show a red **KILLED** badge; suspended agents show an orange **SUSPENDED** badge.

---

### SRE Console (`/sre`)

Agent reliability and SLO tracking (Phase 2 — Agent SRE):

**Circuit breakers table:** Agent, state (`closed` / `open` / `half_open`), failure count, opened-at timestamp. Admin buttons: Trip / Reset.

State transitions:
- `closed → open` when violation rate exceeds 30% (auto-tripped on ingest)
- `open → half_open` automatically after 1 hour
- `half_open → closed` via manual admin reset

**SLO compliance:** Per-agent metric bars showing current vs target:

| Metric | Default target |
|---|---|
| `violation_rate` | ≤ 5% |
| `latency_p99` | ≤ 500ms |
| `availability` | ≥ 99% |

**Error budget:** Days remaining before the SLO window closes (default 30-day window).

---

### Compliance (`/compliance`)

Compliance control dashboard (Phase 2 — Agent Compliance):

**Framework tabs:** OWASP LLM Top 10 · EU AI Act · HIPAA · SOC2

Each tab lists controls with status:

| Status | Meaning |
|---|---|
| **Pass** | Control satisfied by current audit evidence |
| **Warning** | Partially satisfied — action recommended |
| **Fail** | Control not satisfied — remediation required |
| **N/A** | Control not applicable to this configuration |

**EU AI Act countdown** — a header in the EU AI Act tab shows days until the next compliance deadline.

**Export Evidence Pack** — downloads a JSON document with all controls evaluated across all four frameworks. Share this file with your auditors.

**REST API:**
```bash
# Full report
curl http://localhost:8000/api/v1/compliance/report

# Single framework
curl "http://localhost:8000/api/v1/compliance/report?framework=eu_ai_act"

# Evidence pack (download)
curl http://localhost:8000/api/v1/compliance/evidence-pack -o evidence.json
```

---

## Real-time updates

The dashboard subscribes to `ws://localhost:8000/ws/events`. New audit events are pushed from Redis Streams as they arrive — no polling, no page refresh.

The WebSocket reconnects automatically on disconnect. The live badge in the header turns grey when the connection is lost and green when it recovers.

---

## Authentication

OIDC is active when `OIDC_ISSUER` is set (Azure AD, Okta, Google). Auth is skipped in dev mode automatically. RBAC roles come from JWT claims:

| Role | Access |
|---|---|
| `read-only` | View events and audit log |
| `auditor` | Above + approvals view, compliance report and evidence pack |
| `policy-editor` | Above + approve/deny requests, manage webhooks, manage policies |
| `admin` | Full access — kill switch, ring assignment, DSN management, circuit breaker controls |

Department scoping is enforced server-side: users only see events and agents that belong to their department (extracted from the OIDC token). Admins see all departments.
