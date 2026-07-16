# Kshetra Runtime Gateway

**Enterprise AI Agent Governance — built on [Agent Governance Toolkit](https://github.com/microsoft/agent-governance-toolkit)**

> One line wraps any agent. Every decision persisted, visible, and provable across your whole fleet.

![Kshetra dashboard demo](docs/demo.gif)
![Kshetra appinsight](docs/appinsight.png)

Kshetra is not a replacement for AGT — it is the operational platform built on top of it. AGT gives you the policy engine, the framework adapters, and the enforcement primitives. Kshetra adds the multi-tenant dashboard, durable storage, cross-team approval routing, and compliance reporting that turn "governance in one agent" into "governance across your whole organisation."

---

## The problem Kshetra solves

AGT is a genuinely complete enforcement toolkit — policy engine (YAML/OPA/Cedar), zero-trust identity, execution sandboxing, SRE controls, and framework adapters for LangChain, CrewAI, AutoGen, Google ADK, MAF, and more. `govern(tool, policy="policy.yaml")` gives you deterministic allow/deny/require_approval in two lines.

What it deliberately leaves to the implementer:

- **Durable, queryable storage.** AGT ships `FileAuditSink` — an HMAC-signed, hash-chained local JSONL file. There is no Postgres, no multi-tenant schema, no query API shipped out of the box.
- **A dashboard.** AGT has no shipped UI. Every decision is a JSONL line or an in-memory object until you build something to look at it.
- **Cross-team routing.** AGT's approval workflow (`EscalationHandler`, quorum logic, timeout-based auto-deny) is a strong library primitive — but it's a backend you wire up yourself, not a multi-department dashboard with per-team visibility and Slack/Teams notification out of the box.
- **Fleet-wide policy visibility.** Which agents have policies, which don't, which policies never fire, which are out of date — none of this is a shipped view.
- **Compliance evidence generation.** AGT's audit chain is verifiable; turning it into an EU AI Act / HIPAA / SOC2 evidence pack is left to you.

Kshetra implements AGT's `GovernanceEventSink` interface and builds the rest of that stack so you don't have to.

---

## Without Kshetra vs with Kshetra

### Without Kshetra

You pick up AGT and start wiring the operational layer around it:

```
✏️  Postgres schema + migrations   — durable, queryable event storage
✏️  API endpoints                  — how does a UI read events?
✏️  React dashboard                — what do operators look at?
✏️  Approval notification + inbox  — how do reviewers get notified and act?
✏️  Multi-tenant routing           — per-department keys, RBAC scoping
✏️  Sidecar + SQLite WAL           — what happens when the network is down?
✏️  SIGTERM drain                  — what happens when a container exits mid-flush?
✏️  Compliance report generator    — what do auditors actually download?
```

### With Kshetra

```bash
pip install kshetra-agent-os-middleware
docker compose up -d          # starts Postgres, Redis, API, dashboard — every item above is now running
```

```python
from langchain.agents import create_agent
from kshetra import governed_tools, middleware, ApprovalRequiredError

agent = create_agent(
    model=llm,
    tools=governed_tools([get_status, send_email], policy="./policies/"),
    middleware=[middleware(runtime="langchain", policy="./policies/", department="finance", gate_approvals=True)],
)

try:
    result = await agent.ainvoke({"messages": [{"role": "user", "content": "Email the Q3 numbers to the board"}]})
    print(result["messages"][-1].content)
except ApprovalRequiredError as e:
    print(f"Held for review — visible now in the dashboard Approvals tab, ref: {e.event_id}")
except PermissionError as e:
    print(f"Blocked by policy: {e}")
```

No storage code, no dashboard code, no notification code, no WAL, no drain logic. The `require_approval`/`deny` decision above is already persisted to Postgres, tagged to the `finance` department, streamed live to the dashboard, and emitted as an OTel span — because `docker compose up -d` already started all of it.

---

## How governance is composed into your agent

Governance is composed at construction, through each framework's own extension point — `governed_tools()` for tool lists, `middleware()` for LangChain/LangGraph and MAF, `plugin()` for Google ADK. One policy file drives all of them. See [Usage](#usage) for a worked example per framework.

### Governance surfaces

| Trigger | When | Use for |
|---|---|---|
| `prompt` | Before the model runs | Block, require approval, rate-limit on input |
| `response` | After the model returns | Redact PII, block unsafe outputs |
| `tool` | When the agent invokes a tool | Allow/deny specific tools at the tool boundary |
| `any` | Every invocation | Daily caps, blanket alerts, cost controls |

```yaml
# Daily invocation cap — fires on every event regardless of type
- name: daily-cap
  trigger: any
  conditions:
    - rate_limit: {max: 500, window: 86400}
  action: deny
```

```yaml
# Block a specific tool at the tool-call boundary
- name: block-dangerous-tools
  trigger: tool
  condition:
    tool_in: [send_email]        # deny-list; other tools stay allowed
  action: deny
  severity: high
```

Tool governance from the same policy is available via `middleware()`/`plugin()` for MAF, LangChain/LangGraph, and Google ADK, or via `governed_tools()` for any framework that accepts a plain tool list (including CrewAI and OpenAI Agents).

---

## Using AGT alongside Kshetra

`governed_tools()` / `middleware()` cover tool allow/deny from your policy. Reach for AGT's own framework adapters when you need finer intervention than allow/deny — inspecting or mutating tool arguments and results, or hooking agent startup/shutdown.

Kshetra implements AGT's `GovernanceEventSink` interface, so AGT's own governance events route through Kshetra automatically — same storage, same dashboard, same OTel export, no additional wiring:

```python
from agent_governance_toolkit.adapters import guard_langchain_tool

safe_search = guard_langchain_tool(search_tool)   # AGT: arg/result inspection
tools = governed_tools([safe_search])              # Kshetra: allow/deny + audit + storage
```

---

## Observability — built-in dashboard or your own stack

### Built-in dashboard

```bash
docker compose up -d
open http://localhost:3000
```

| Page | What you see |
|---|---|
| Audit Log | Every governance event, decision, policy matched, latency |
| Live Events | Real-time stream via WebSocket |
| Policy Observatory | Coverage gaps, policy drift, unmatched events |
| Approval Inbox | Pending requests, one-click approve or deny |
| Agent Health | Per-agent violation rate, decision breakdown, SLO status |
| Trust Map | Agent-to-agent communication graph, trust scores, DIDs |
| Runtime Rings | Ring level assignments, kill switch |

### Your own observability stack

```python
# Azure Application Insights
from azure.monitor.opentelemetry import configure_azure_monitor
configure_azure_monitor(connection_string="InstrumentationKey=...")

# Grafana / Jaeger / any OTel backend
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
trace.get_tracer_provider().add_span_processor(
    BatchSpanProcessor(OTLPSpanExporter(endpoint="http://tempo:4317"))
)
```

Every governance evaluation emits a `kshetra.governance.evaluate` span with:

| Attribute | Value |
|---|---|
| `governance.decision` | `allow` / `deny` / `redact` / `require_approval` |
| `governance.policy_name` | matched policy or `null` |
| `governance.department` | department from DSN |
| `governance.agent_id` | agent identifier |
| `governance.severity` | `low` / `medium` / `high` / `critical` |
| `governance.alert` | `true` / `false` |

```kusto
dependencies
| where name == "kshetra.governance.evaluate"
| where customDimensions["governance.decision"] == "deny"
| where timestamp > ago(24h)
| summarize count() by tostring(customDimensions["governance.agent_id"]), bin(timestamp, 1h)
```

Both paths run simultaneously — events persist to Postgres and emit OTel spans on every call, no extra configuration required.

---

## No event loss — API and sidecar delivery

Every governance decision is an audit record. Losing one is a compliance gap.

### API mode — managed cloud environments

```
governed agent call
    → asyncio in-process queue (non-blocking)
    → background worker → POST /api/v1/ingest
    → transient failure → exponential backoff + retry
    → SIGTERM received → drain queue before exit
```

### Sidecar mode — VMs, on-prem, Kubernetes

The SDK detects a sidecar socket automatically — no code change, no environment variable.

```
governed agent call
    → Unix socket /tmp/kshetra.sock
    → Sidecar collector receives event
    → writes to SQLite WAL with fsync   ← survives sidecar crash or OOM kill
    → sends "ok" ack only after commit  ← SDK knows event is safe
    → flush loop → POST /api/v1/ingest
    → network partition → events accumulate in WAL, flush resumes on reconnect
```

```yaml
containers:
  - name: my-agent
    image: my-agent:latest
    volumeMounts:
      - name: kshetra-sock
        mountPath: /tmp

  - name: kshetra-collector
    image: kshetra/collector:latest
    env:
      - name: KSHETRA_BACKEND_URL
        value: "http://kshetra-backend:8000/api/v1/ingest"
    volumeMounts:
      - name: kshetra-sock
        mountPath: /tmp
      - name: kshetra-wal
        mountPath: /buffer

volumes:
  - name: kshetra-sock
    emptyDir: {}
  - name: kshetra-wal
    emptyDir: {}
```

Or via Docker Compose: `docker compose --profile sidecar up -d`.

**Collector environment variables:**

| Variable | Default | Description |
|---|---|---|
| `KSHETRA_DSN` | required | Full ingest URL with API key as username |
| `KSHETRA_SOCKET` | `/tmp/kshetra.sock` | Unix socket path |
| `KSHETRA_BUFFER_DB` | `/buffer/events.db` | SQLite WAL path |
| `KSHETRA_FLUSH_INTERVAL` | `5` | Seconds between flush attempts |
| `KSHETRA_BATCH_SIZE` | `50` | Max events per flush request |

### Failure scenario coverage

| Scenario | API mode | Sidecar mode |
|---|---|---|
| Transient network error | Retry with backoff | WAL buffers, retry on reconnect |
| Backend down (minutes) | Queue fills, retry | WAL buffers indefinitely |
| Agent process crash mid-flush | In-flight events may be lost | WAL already committed — safe |
| Container SIGTERM | Queue drains before exit | WAL flush completes |
| Sidecar OOM / crash | n/a | WAL on shared volume, survives restart |
| Network partition (hours) | Queue bounded — may overflow | WAL grows on disk, flushes when resolved |

The SDK probes `/tmp/kshetra.sock` at startup. Socket present → sidecar mode. No socket → API mode.

---

## Enterprise use cases

### Financial services — multi-team agent fleet

A bank runs 15 agent teams across trading, compliance, customer service, and risk. Each team has its own DSN key and department-scoped policies. The org-level policy blocks all agents from transmitting account numbers in plain text. The trading department adds a `require_approval` rule for any prompt mentioning transaction values above $50,000.

All 15 teams share one Kshetra deployment. Each team sees only their own agents in the dashboard. The CISO sees all of them.

```yaml
- name: no-plaintext-account-numbers
  trigger: response
  conditions:
    - content_matches: "\\b[0-9]{8}-[0-9]{6}\\b"
  action: redact
 
- name: large-transaction-approval
  trigger: prompt
  conditions:
    - content_matches: "(\\$|AUD)\\s?[5-9][0-9],000|[0-9]{3},000"
  action: require_approval
```

### Healthcare — PHI redaction + HIPAA evidence

A hospital deploys agents for clinical documentation, scheduling, and patient communication. Every response is evaluated against a `data_classification: phi` condition. PHI in agent outputs is redacted before it reaches the caller.

### Platform team — shared agent infrastructure

A platform engineering team provisions Kshetra as internal infrastructure. Product teams register their agents via DSN and own their policy directory. The Policy Observatory shows the platform team which agents have no policies, which policies never fire, and which agents generate the most violations — without querying Postgres directly.

---

## Architecture

```
 ┌───────────────────────────────────────────────────────────────┐
 │  Your Python application                                      │
 │                                                               │
 │   agent = create_agent(..., tools=governed_tools(...),        │
 │       middleware=[middleware(runtime="langchain", ...)])      │
 │                                                               │
 │  ┌────────────────────────────────────────────────────────┐   │
 │  │  GovernanceRunner (composed via native middleware)     │   │
 │  │                                                        │   │
 │  │  1. Hook prompt / tool / response surfaces             │   │
 │  │  2. Evaluate against YAML/OPA/Cedar policies  <0.1ms   │   │
 │  │  3. ALLOW → run | DENY → raise | REDACT → scrub        │   │
 │  │  4. REQUIRE_APPROVAL → hold or log post-hoc            │   │
 │  │  5. Emit GovernanceEvent via WAL queue (non-blocking)  │   │
 │  └────────────────────────────────────────────────────────┘   │
 │                     │                                         │
 └─────────────────────│─────────────────────────────────────────┘
                       │
           ┌───────────┴────────────┐
           │                        │
     ┌─────▼──────┐          ┌──────▼──────┐
     │ Direct HTTP│          │  Sidecar    │
     │ Queue      │          │  Collector  │
     │ (default)  │          │  (K8s/VMs)  │
     └────────────┘          └─────────────┘
           │                        │
           └──────────┬─────────────┘
                      ▼
          ┌───────────────────────┐
          │  FastAPI Backend      │
          │  POST /api/v1/ingest  │
          │  PostgreSQL   Redis   │
          └───────────┬───────────┘
                      ▼
          ┌───────────────────────┐
          │  React Dashboard      │
          │  http://localhost:3000│
          └───────────────────────┘
```

---

## Quick Start

**Prerequisites:** Docker Desktop, Python 3.11+

```bash
git clone https://github.com/kshetra-ai/kshetra-runtime-gateway
cd kshetra-runtime-gateway
cp .env.example .env
docker compose up -d
```

Open [http://localhost:3000](http://localhost:3000). The setup wizard at `/setup` generates your first DSN API key:

```bash
KSHETRA_DSN=http://your-api-key@localhost:8000/api/v1/ingest
```

```bash
pip install kshetra-agent-os-middleware
```

---

## Usage

Pick the factory that matches your framework's own extension point.

### Configure once, use everywhere

```python
import kshetra

kshetra.configure(
    policy="./policies",
    department="finance",
    agent_id="TravelAgent",
)
```

```bash
KSHETRA_POLICY_PATH=./policies
KSHETRA_DEPARTMENT=finance
KSHETRA_AGENT_ID=TravelAgent
KSHETRA_DSN=http://api-key@kshetra.yourcompany.com/api/v1/ingest
```

Precedence: explicit call argument > env var > `configure()` > built-in default.
The built-in default (when nothing above is set) is a `policies/` directory next
to the **calling file** — resolved from the caller's own location, not the
process's working directory, so it never silently depends on where the process
happens to be launched from.

`policy=` also accepts an ordered list — `[org_path, department_path,
agent_path]` (1-3 entries) — merged with deny-wins-across-all-tiers precedence.
This lets an organization host org-wide policy at one shared location (a
mounted/synced network path, or an installed policy package) while each agent
keeps only its own agent-specific rules locally, with no copying:

```python
middleware(
    runtime="langchain",
    policy=["//shared/org-policies", "./department-policies", "./policies"],
)
```

### Microsoft Agent Framework

```python
from agent_framework import Agent
from kshetra import governed_tools, middleware

agent = Agent(
    client=client,
    name="TravelAgent",
    tools=governed_tools([get_weather, send_email]),
    middleware=middleware(runtime="maf"),
)
result = await agent.run("Best 3 spots in Paris")
```

### LangChain / LangGraph

```python
from langchain.agents import create_agent
from kshetra import governed_tools, middleware

agent = create_agent(
    model=llm,
    tools=governed_tools([get_status, send_email]),
    middleware=[middleware(runtime="langchain")],
)
result = await agent.ainvoke({"messages": [{"role": "user", "content": "Status of X?"}]})
```

### Google ADK

The plugin registers on the Runner, not the agent:

```python
from google.adk import Agent
from google.adk.runners import InMemoryRunner
from kshetra import governed_tools, plugin

root_agent = Agent(
    name="TravelAgent",
    model="gemini-2.5-flash",
    tools=governed_tools([get_weather, send_email]),
)
runner = InMemoryRunner(agent=root_agent, plugins=[plugin()])
result = await runner.run_debug("Best 3 spots in Paris")
```

> ADK wraps exceptions raised inside a plugin callback into a generic `RuntimeError` (the original `PermissionError`/`ApprovalRequiredError` is preserved as `e.__cause__`) — catch `RuntimeError` here, not `PermissionError` directly.

### CrewAI and OpenAI Agents

No native `middleware()`/`plugin()` binding yet — use `governed_tools()` alone for portable tool-list filtering.

### Factory parameters

| Parameter | Default | Description |
|---|---|---|
| `policy` | `policies/` next to the calling file | A single path, or `[org, department, agent]` (1-3 entries) |
| `runtime` (middleware only) | — | `"langchain"` or `"maf"` |
| `agent_id` | `"kshetra-agent"` | Identifier used in audit logs, policy scoping, dashboard |
| `department` | `KSHETRA_DEPARTMENT` env or `"default"` | Department for multi-tenant scoping |
| `gate_approvals` (middleware/plugin only) | `False` | Hold execution until a human approves |

A prompt- or tool-tier DENY raises `PermissionError`; a gated REQUIRE_APPROVAL raises `ApprovalRequiredError`.

---

## Writing policies

### Policy anatomy

```yaml
- name: block-prompt-injection
  description: Block attempts to override agent instructions
  trigger: prompt          # prompt | response | tool | any
  condition:
    content_matches: "(ignore previous instructions|you are now|jailbreak)"
  action: deny             # allow | deny | redact | require_approval
  severity: critical       # low | medium | high | critical
  alert: true               # fires webhook + alert badge in dashboard
```

### Condition reference

| Condition key | Fires when… |
|---|---|
| `content_matches: "regex"` | Payload text matches regex (or named pattern set) |
| `tool_in: ["send_email", "delete_file"]` | Tool name is in this deny-list |
| `tool_not_in: ["search", "read_file"]` | Tool is not in this allow-list |
| `tool_matches: "^sudo$"` | Tool name matches regex |
| `path_matches: "^/etc/"` | File path matches regex |
| `url_not_in: "${APPROVED_DOMAINS}"` | HTTP URL is not in env-var CSV allowlist |
| `rate_limit: {max_per_minute: N, scope: agent_id}` | Agent exceeds N calls per minute |
| `data_classification: "restricted"` | Action's classification field matches |
| `audit_fields_missing: true` | Required audit fields absent from the action |

**Built-in named pattern sets:**

| Name | Detects |
|---|---|
| `pii_patterns` | SSN, credit card, email, phone number |
| `phi_patterns` | Patient records, diagnoses, date of birth |
| `credential_patterns` | Passwords, API keys, private keys, GitHub PATs |
| `financial_data_patterns` | Card numbers, IBAN, SWIFT codes |
| `prompt_injection_patterns` | Common jailbreak phrases |

### Policy bundles included

| Bundle | Use case |
|---|---|
| `policies/baseline.yaml` | PII redaction, file access, privilege escalation, rate limits |
| `policies/financial-services.yaml` | SOX, trading restrictions |
| `policies/healthcare.yaml` | HIPAA guards |
| `policies/general-enterprise.yaml` | DLP, rate limits, file access |

### Three-tier policy hierarchy

Two ways to lay out org/department/agent tiers — pick whichever fits how the
files are hosted.

**Convention: one root, nested subdirectories** (good for a single local checkout):

```
policies/
├── *.yaml                          # Tier 1 — org-wide, all agents
├── departments/
│   └── finance/
│       └── trading.yaml            # Tier 2 — this department only
└── agents/
    └── PaymentAgent/
        └── overrides.yaml          # Tier 3 — this agent only
```

**Explicit: `policy=[org, department, agent]`** (good when org/department policy
lives somewhere else entirely — a shared network path, a mounted storage
account, an installed policy package — and you don't want to copy it into every
agent's repo). Each entry is a flat directory; no subdirectory-naming
convention required:

```python
middleware(policy=["//shared/org-policies", "//shared/dept-finance", "./policies"])
```

Both forms merge with the same precedence: **true deny-wins across all
tiers** — a DENY at any level beats an ALLOW at any other level, regardless of
which tier matched. Within the same decision type, org > department > agent
only breaks ties.

---

## Human-in-the-loop approvals

```yaml
- name: require-approval-sensitive-region
  description: Requests about conflict zones need human review
  trigger: prompt
  condition:
    content_matches: "(war zone|conflict zone|military base|restricted region)"
  action: require_approval
  severity: high
  alert: true
```

### Pattern A — post-hoc audit (default, `gate_approvals=False`)

The agent runs immediately; a `require_approval` decision creates an approval record in the background, visible in the dashboard's Approvals tab. No exception raised.

### Pattern B — gate (hold until approved, `gate_approvals=True`)

```python
from kshetra import ApprovalRequiredError, wait_for_approval

try:
    result = await agent.ainvoke({"messages": [{"role": "user", "content": user_input}]})
    print(result["messages"][-1].content)

except ApprovalRequiredError as e:
    print(f"Held for review — ref: {e.event_id}, policy: {e.policy_name}")
    decision = await wait_for_approval(e.event_id, timeout=120)

    if decision == "approved":
        result = await ungated_agent.ainvoke({"messages": [{"role": "user", "content": user_input}]})
        print(result["messages"][-1].content)
    else:
        print("Request was denied by a reviewer.")

except PermissionError as e:
    print(f"Blocked by policy: {e}")
```

`wait_for_approval()` polls `GET /api/v1/approvals/by-event/{event_id}` every 5 seconds.

### Non-dashboard approvals (webhook)

```bash
KSHETRA_APPROVAL_WEBHOOK_URL=https://hooks.slack.com/services/T.../B.../...
```

```json
{
  "event": "approval_required",
  "approval_id": "abc123",
  "event_id": "evt-uuid-here",
  "agent_id": "TravelAgent",
  "department": "engineering",
  "policy_name": "require-approval-sensitive-region",
  "approve_url": "POST /api/v1/approvals/abc123/approve",
  "deny_url":    "POST /api/v1/approvals/abc123/deny"
}
```

---

## Built-in Dashboard

| Page | Route | What it shows |
|---|---|---|
| **Overview** | `/` | Org-level summary, department comparison table, live event stream |
| **Audit Log** | `/audit` | Full event history, filterable by department, agent, decision; CSV export |
| **Policy Observatory** | `/observatory` | Coverage matrix, effectiveness, version drift, gaps |
| **Agent Health** | `/agents` | Agent cards with health score 0–100 |
| **Approvals** | `/approvals` | Human-in-the-loop inbox |
| **Department** | `/dept/:id` | Per-department summary with per-agent breakdown |
| **Agent Detail** | `/agents/:id` | Full event history for one agent; OTel deep-link per row |
| **Setup Wizard** | `/setup` | First-run wizard, DSN key generation |
| **Trust Map** | `/trust-map` | Agent identity graph, DID + trust scores, impersonation alerts |
| **Runtime Rings** | `/runtime` | Ring assignment, kill switch |

### Services

| Service | Port | Description |
|---|---|---|
| React dashboard | 3000 | Governance UI |
| FastAPI backend | 8000 | REST + WebSocket API |
| PostgreSQL | 5433 | Audit event persistence |
| Redis | 6379 | Real-time event stream |
| Collector (sidecar profile) | — | Durable event delivery |

### Authentication

OIDC is active when `OIDC_ISSUER` is set (Azure AD, Okta, Google). RBAC roles come from the JWT:

| Role | Access |
|---|---|
| `read-only` | View events and audit log |
| `auditor` | Above + approvals view, compliance report |
| `policy-editor` | Above + approve/deny requests, manage webhooks |
| `admin` | Full access — kill switch, ring assignment, DSN management |

---

## Deployment

```bash
docker compose up -d
docker compose --profile sidecar up -d   # with sidecar collector
```

### Production environment variables

```bash
POSTGRES_DSN=postgresql://user:pass@host:5432/kshetra
REDIS_URL=redis://host:6379
KSHETRA_DEV_API_KEY=change-me-in-prod
OIDC_ISSUER=https://login.microsoftonline.com/YOUR_TENANT/v2.0
JWT_SECRET=your-jwt-secret
AUDIT_RETENTION_DAYS=90
KSHETRA_APPROVAL_WEBHOOK_URL=https://hooks.slack.com/services/...
APPLICATIONINSIGHTS_CONNECTION_STRING=InstrumentationKey=...
VITE_API_BASE_URL=https://kshetra.yourcompany.com
VITE_OTEL_DEEP_LINK_TEMPLATE=https://portal.azure.com/.../{trace_id}
```

### Pluggable backends

| Layer | Options |
|---|---|
| Event bus | Redis (default), Azure Event Hubs, Apache Kafka, Amazon Kinesis |
| Storage | PostgreSQL (default), TimescaleDB, Splunk, Azure Synapse |
| KMS | Local (default), Azure Key Vault, AWS KMS, HashiCorp Vault |

---

## Tech stack

| Layer | Technology |
|---|---|
| Agent interception | Python · AGT |
| Policy engine | YAML · OPA Rego · Cedar |
| Event delivery | asyncio queue · Unix socket · SQLite WAL |
| Backend API | FastAPI · PostgreSQL · Redis |
| Dashboard | React 18 · TypeScript · Tailwind · Recharts |
| Auth | JWT · OIDC · Azure AD |
| Dev deployment | Docker Compose |
| Prod deployment | Azure AKS · Container Apps |

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, tests, and Git workflow.

---

## License

MIT — built on [Microsoft Agent Governance Toolkit](https://github.com/microsoft/agent-governance-toolkit) (MIT).