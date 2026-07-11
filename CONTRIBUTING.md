# Contributing to Kshetra Runtime Gateway

This document covers local machine setup, how to run tests, and the Git branch strategy for all contributors.

---

## Prerequisites

| Tool | Version | Install |
|---|---|---|
| Python | 3.11+ | [python.org](https://www.python.org/downloads/) |
| Node.js | 20+ | [nodejs.org](https://nodejs.org/) |
| Docker Desktop | latest | [docker.com](https://www.docker.com/products/docker-desktop/) |
| Git | any recent | [git-scm.com](https://git-scm.com/) |

---

## Local machine setup

### 1. Clone and enter the repo

```bash
git clone https://github.com/kshetra-ai/kshetra-runtime-gateway
cd kshetra-runtime-gateway
```

### 2. Copy the environment file

```bash
cp .env.example .env
```

Open `.env` and set at minimum:

```bash
KSHETRA_DEV_API_KEY=dev         # default; used as the seed API key
POSTGRES_DSN=postgresql://kshetra:kshetra@localhost:5433/kshetra
REDIS_URL=redis://localhost:6379
```

### 3. Start the stack

```bash
docker compose up -d
```

This starts PostgreSQL (port 5433), Redis (6379), the FastAPI backend (8000), and the React dashboard (3000). Run migrations and seed data happen automatically on first startup.

Verify everything is healthy:

```bash
docker compose ps           # all services should show "healthy"
curl http://localhost:8000/api/v1/health
# → {"status": "ok", "postgres": "ok", "redis": "ok"}
```

Open the dashboard: [http://localhost:3000](http://localhost:3000)

### 4. Install the SDK in editable mode (for backend and middleware work)

```bash
# Python virtual environment (recommended)
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# SDK package
pip install -e packages/agent-os-middleware

# Backend dependencies
pip install -r backend/requirements.txt

# Audit logger (if you're working on that package)
pip install -e packages/audit_logger
```

Verify the import works:

```bash
python -c "from kshetra import governed_tools, middleware, plugin, configure; print('SDK OK')"
```

### 5. Install frontend dependencies

```bash
cd frontend
npm install
```

---

## Running the backend locally (without Docker)

If you prefer to run the FastAPI server outside Docker (faster iteration on backend code):

```bash
# Make sure Postgres and Redis are running (Docker is fine for these)
docker compose up -d postgres redis

# Start the backend
cd backend
uvicorn main:app --reload --port 8000
```

The `--reload` flag hot-reloads on file save. Note: changes to `packages/agent-os-middleware` require a `pip install -e` re-run if you add new attributes to classes (Python caches `.pyc` bytecode).

### Clearing stale bytecode

If you add new `__init__` attributes to a class and get unexpected `AttributeError`, clear the cache:

```bash
# Windows PowerShell
Get-ChildItem -Recurse -Filter __pycache__ | Remove-Item -Recurse -Force
# Linux/macOS
find . -type d -name __pycache__ -exec rm -rf {} +

pip install -e packages/agent-os-middleware
```

---

## Running the frontend locally (without Docker)

```bash
cd frontend
npm run dev       # starts on http://localhost:5173
```

Set `VITE_API_BASE_URL=http://localhost:8000` in `frontend/.env.local` so it points to your local backend.

---

## Running tests

### Backend tests

```bash
# From the repo root, with the venv active:
pytest backend/ -q

# Run a single test file:
pytest backend/tests/test_ingest.py -v

# Run with coverage:
pytest backend/ --cov=backend --cov-report=term-missing
```

Tests use `pytest-asyncio`. The test suite runs against a real in-memory database where possible and mocks external services (Redis, httpx). Target: all tests green before opening a PR.

### SDK / middleware tests

```bash
pytest packages/agent-os-middleware/ -q
```

### Frontend type check

```bash
cd frontend
npm run build     # TypeScript compilation + Vite build — must be clean before PR
```

---

## Running with the sidecar collector

To test the full sidecar delivery path locally:

```bash
docker compose --profile sidecar up -d
```

This starts the collector container alongside the stack. The collector mounts a shared volume for the Unix socket (`/tmp/kshetra.sock`) and a SQLite buffer (`/buffer/events.db`).

Your agent code needs no changes — the SDK probes the socket at startup and switches to sidecar mode automatically.

To watch collector logs:

```bash
docker compose logs -f collector
```

---

## Making a test agent call

Governance is composed at construction — see the README's [Usage](README.md#usage)
section for the full picture (MAF, LangChain/LangGraph, Google ADK). With the
stack running, open a Python shell and try the MAF example:

```python
import asyncio, os
os.environ["KSHETRA_DSN"] = "http://dev@localhost:8000/api/v1/ingest"

from agent_framework import Agent           # or any framework you use
from kshetra import governed_tools, middleware

# Replace with your actual agent setup
agent = Agent(
    client=your_chat_client,
    name="TestAgent",
    instructions="You are a helpful assistant.",
    tools=governed_tools([]),
    middleware=middleware(runtime="maf", policy="./policies/"),
)

async def test():
    result = await agent.run("List the best tourist spots in Paris.")
    print(result.text)

asyncio.run(test())
```

Then check [http://localhost:3000/audit](http://localhost:3000/audit) — the event should appear within a few seconds.

---

## Project structure

```
kshetra-runtime-gateway/
├── backend/                     # FastAPI REST API + WebSocket
│   ├── main.py                  # App factory, lifespan, router mounting
│   ├── db.py                    # asyncpg pool, Redis, run_migrations()
│   ├── routers/                 # One file per feature area
│   └── tests/                   # pytest test suite
├── packages/
│   ├── agent-os-middleware/     # The kshetra SDK — composition-only governance
│   │   └── kshetra/
│   │       ├── compose.py       # Public factories: governed_tools/middleware/plugin
│   │       ├── config.py        # kshetra.configure() global defaults + resolvers
│   │       ├── runner.py        # GovernanceRunner — framework-neutral policy gate
│   │       ├── binding/         # Per-framework middleware (langchain.py, maf.py)
│   │       ├── adapters/        # AGT kernel wiring (langchain.py, maf.py, adk.py)
│   │       ├── evaluator.py     # PolicyEvaluator, three-tier evaluation
│   │       ├── decision.py      # Decision enum, ApprovalRequiredError
│   │       ├── wal.py           # DirectHTTPQueue / UnixSocketQueue
│   │       ├── approval_poll.py # wait_for_approval() helper
│   │       ├── _helpers.py      # Policy discovery, department resolution
│   │       └── __init__.py      # Public exports
│   └── audit_logger/            # Async event writer backends
├── collector/
│   └── main.py                  # Sidecar: Unix socket + SQLite WAL + flush loop
├── frontend/                    # React 18 + TypeScript dashboard
│   └── src/
│       ├── App.tsx              # Routes + nav
│       ├── pages/               # One file per dashboard page
│       └── api/index.ts         # All backend API calls
├── policies/                    # Default YAML policy bundles
├── docs/                        # Architecture and integration guides
└── docker-compose.yml
```

---

## Branch strategy

`main` is the primary branch. Create a feature branch, open a PR into `main`, and merge when reviewed.

```
main
├── feat/approval-webhook-retry
├── fix/policy-eval-tier-order
└── docs/otel-guide
```

| Branch | Purpose |
|---|---|
| `main` | Always deployable — all PRs merge here |
| `feat/description` | New feature |
| `fix/description` | Bug fix |
| `docs/description` | Documentation only |
| `chore/description` | Config, tooling, Docker |
| `test/description` | Tests only |

### Starting work

```bash
git checkout main
git pull origin main
git checkout -b feat/your-feature
git push -u origin feat/your-feature
```

### Commit message format

```
<type>: <short description in sentence case>
```

| Type | When |
|---|---|
| `feat` | New feature or file |
| `fix` | Bug fix |
| `docs` | Documentation only |
| `chore` | Config, tooling, Docker |
| `test` | Adding or updating tests |
| `refactor` | Code change with no behaviour change |

**Examples:**

```bash
git commit -m "feat: add require_approval decision to eval tier"
git commit -m "fix: clear stale pycache after adding _gate_approvals attribute"
git commit -m "docs: add OTel App Insights integration guide"
git commit -m "test: add approval gate end-to-end test"
```

### Opening a pull request

- Base: `main`
- Title: concise description of the change
- Body: what changed and why; link any related issues

At least one review is required before merge.

### After merging

```bash
git checkout main
git pull origin main
git branch -d feat/your-feature
```

---

## Tagging a release

```bash
git tag -a v1.x.0 -m "Release: short description"
git push origin v1.x.0
```

---

## Questions

Open a GitHub issue or start a discussion in the repository.
