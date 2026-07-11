# Getting Started

## Prerequisites

| Tool | Version | Required for |
|---|---|---|
| Docker Desktop | latest | Running the full stack |
| Python | 3.11+ | Agent development |
| Node.js | 20+ | Frontend development only |
| Git | any | Cloning the repo |

---

## 1. Clone and configure

```bash
git clone https://github.com/kshetra-ai/kshetra-runtime-gateway
cd kshetra-runtime-gateway
cp .env.example .env
```

The defaults in `.env.example` are safe for local development. Optionally set a strong JWT secret:

```bash
JWT_SECRET=$(openssl rand -hex 32)   # Linux/macOS
```

---

## 2. Start the stack

```bash
docker compose up -d
```

Services start in order: postgres → redis → fastapi → react.

| URL | Service |
|---|---|
| http://localhost:3000 | Governance dashboard |
| http://localhost:8000/docs | FastAPI Swagger UI |
| http://localhost:8000/api/v1/health | Health check |

Verify everything is up:

```bash
docker compose ps
curl http://localhost:8000/api/v1/health
# → {"status": "ok", "postgres": "ok", "redis": "ok"}
```

---

## 3. Generate a DSN key

Open the Setup Wizard at http://localhost:3000/setup:

1. **Health check** — confirms postgres and redis are reachable.
2. **Generate DSN** — enter a team name; copy the DSN shown. It looks like:
   ```
   http://your-api-key@localhost:8000/api/v1/ingest
   ```
3. **Integrate** — ready-to-paste code snippets for your agent project.

The dev stack seeds a default key `dev` automatically. For quick local testing, you can use:

```bash
KSHETRA_DSN=http://dev@localhost:8000/api/v1/ingest
```

---

## 4. Install the SDK

In your agent project (separate virtualenv from this repo):

```bash
pip install kshetra-agent-os-middleware
```

Set your DSN:

```bash
export KSHETRA_DSN=http://your-api-key@localhost:8000/api/v1/ingest
export KSHETRA_DEPARTMENT=engineering   # optional — defaults to "default"
```

---

## 5. Wrap your agent

```python
from kshetra import govern

# Your existing agent — no changes to it
agent = govern(your_existing_agent, policy="./policies/")

# Call exactly as before
result = await agent.run("What are the top tourist spots in Tokyo?")
print(result.text)

# Always close when done — drains any queued events
await agent.aclose()
```

`govern()` auto-discovers `KSHETRA_DSN` from the environment. Open the dashboard at http://localhost:3000/audit — your event should appear within a few seconds.

---

## 6. Add your first policy

Create `policies/baseline.yaml` in your agent project:

```yaml
- name: block-prompt-injection
  trigger: prompt
  condition:
    content_matches: "(ignore previous instructions|you are now|jailbreak)"
  action: deny
  severity: critical
  alert: true

- name: redact-pii-in-response
  trigger: response
  condition:
    content_matches: pii_patterns   # built-in: SSN, card, email, phone
  action: redact
  severity: high
```

Restart your agent process — policies are loaded at `govern()` call time.

See [writing-policies.md](writing-policies.md) for the full condition and action reference.

---

## 7. Enable the sidecar collector (optional — near-zero event loss)

The sidecar buffers events to a local SQLite WAL before forwarding to the gateway. Use it in production Kubernetes deployments where you cannot afford event loss during outages.

**Docker Compose:**

```bash
docker compose --profile sidecar up -d
```

No code change is needed — the SDK detects the Unix socket and switches to sidecar mode automatically.

**Kubernetes:** See [architecture.md](architecture.md) for the sidecar Pod spec.

---

## 8. Enable human-in-the-loop approvals (optional)

Add a `require_approval` rule to your policy:

```yaml
- name: require-approval-sensitive-region
  trigger: prompt
  condition:
    content_matches: "(war zone|conflict zone|military base)"
  action: require_approval
  severity: high
  alert: true
```

Then use `gate_approvals=True` in your agent code to hold execution until a reviewer decides:

```python
from kshetra import govern, ApprovalRequiredError, wait_for_approval

agent = govern(your_agent, policy="./policies/", gate_approvals=True)

try:
    result = await agent.run(user_input)
except ApprovalRequiredError as e:
    print(f"Held for review — ref: {e.event_id}")
    decision = await wait_for_approval(e.event_id, timeout=120)
    if decision == "approved":
        result = await agent.run(user_input, _skip_approval_gate=True)
    else:
        print("Request was denied.")
```

Reviewers approve or deny in the dashboard at http://localhost:3000/approvals.

---

## 9. Add OpenTelemetry export (optional)

Kshetra automatically emits `kshetra.governance.evaluate` spans if an OTel `TracerProvider` is configured. For Azure Application Insights:

```bash
pip install azure-monitor-opentelemetry opentelemetry-api
```

```python
import os
from azure.monitor.opentelemetry import configure_azure_monitor

configure_azure_monitor(
    connection_string=os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"]
)
# govern() call is unchanged — no extra parameters needed
```

See [otel-integrations.md](otel-integrations.md) for Grafana/Tempo, Datadog, and Google Cloud Trace.

---

## Common commands

```bash
# Start the full stack
docker compose up -d

# Start with sidecar collector
docker compose --profile sidecar up -d

# Tail logs
docker compose logs -f fastapi
docker compose logs -f collector

# Stop everything (keeps volumes)
docker compose down

# Stop and wipe the database (fresh start)
docker compose down -v

# Rebuild after code changes to backend or frontend
docker compose build fastapi
docker compose up -d fastapi
```
