# kshetra-agent-os-middleware

Framework-agnostic AI-agent governance — built on the
[Agent Governance Toolkit](https://github.com/microsoft/agent-governance-toolkit).

Kshetra composes governance (policy-driven **prompt / response / tool** control,
PII redaction, approval gating, rate limiting, and audit events) **into your agent
at construction** through each framework's native extension point. There is no
retrofit wrapper and no framework-name detection — you pick the factory that
matches how your framework extends.

## Install

```bash
pip install kshetra-agent-os-middleware
# framework extras: [maf] [langchain] [adk] — plus [opa] [otel] [azure-monitor]
```

## Composition API

```python
from kshetra import governed_tools, middleware, plugin

# Tools — guard tools before they reach the agent (portable)
tools = governed_tools([search, send_email], policy="./policies")

# Middleware — LangChain / LangGraph create_agent, or Microsoft Agent Framework
mw = middleware(runtime="langchain", policy="./policies")   # or runtime="maf"

# Plugin — Google ADK
adk_plugin = plugin(policy="./policies")
```

Example (LangChain / LangGraph `create_agent`):

```python
from langchain.agents import create_agent
agent = create_agent(
    model=llm,
    tools=governed_tools([get_status], policy="./policies"),
    middleware=[middleware(runtime="langchain", policy="./policies")],
)
# Governed LangChain/LangGraph agents are invoked asynchronously:
result = await agent.ainvoke({"messages": [{"role": "user", "content": "..."}]})
```

> Invocation: LangChain/LangGraph governed agents use **`await agent.ainvoke(...)`**;
> MAF governed agents use **`await agent.run(...)`**; ADK's `plugin()` registers
> on the **Runner** (`InMemoryRunner(agent=root_agent, plugins=[plugin()])`), not
> the agent — and ADK wraps every plugin-callback exception into `RuntimeError`
> (catch that, not `PermissionError` directly; the original is `e.__cause__`).
> The governance middleware/plugin is async throughout.

## Configure once, use everywhere

Set defaults in code and/or env instead of passing `policy=` every call:

```python
import kshetra
kshetra.configure(policy="./policies", department="finance", agent_id="TravelAgent")
mw = kshetra.middleware(runtime="langchain")   # inherits policy/department/agent_id
```

```bash
KSHETRA_POLICY_PATH=./policies
KSHETRA_DEPARTMENT=finance
KSHETRA_AGENT_ID=TravelAgent
KSHETRA_DSN=http://api-key@localhost:8000/api/v1/ingest
```

`agent_id` is the dashboard name for the agent (default `"kshetra-agent"`); also
settable per-agent via the factory `agent_id=` argument.

**Precedence for every setting:** explicit call argument > env var > `configure()`
> built-in default. The built-in default for `policy` is a `policies/` directory
next to the *calling file*, not the process's working directory.

`policy=` also accepts an ordered list — `[org_path, department_path,
agent_path]` (1-3 entries) — merged with true deny-wins-across-all-tiers
precedence, so org-wide policy can live at one shared location without being
copied into every agent's repo. See the
[repository README](https://github.com/kshetra-ai/kshetra-runtime-gateway#writing-policies)
for details.

## Governance surfaces & framework support

Policy rules select a surface via `trigger:` — `prompt | response | tool | any` —
and the same policy drives every framework.

| Framework | Compose via | Tool allow / deny |
|---|---|---|
| Microsoft Agent Framework (`agent_framework`) | `middleware(runtime="maf")` | ✅ / ✅ |
| LangChain / LangGraph (`create_agent`) | `middleware(runtime="langchain")` + `governed_tools()` | ✅ / ✅ |
| Google ADK | `plugin()` | ✅ / ✅ |
| any framework taking a tool list | `governed_tools()` | ✅ / ✅ |

See the [repository README](https://github.com/kshetra-ai/kshetra-runtime-gateway)
for full documentation (dashboard, event delivery, policy authoring, compliance).

## License

MIT — built on Microsoft Agent Governance Toolkit (MIT).
