# OpenTelemetry Integrations

Kshetra emits a `kshetra.governance.evaluate` span on every policy check. Spans attach to the active OTel span in the calling thread — each governance decision appears nested inside the request trace that triggered it.

Span attributes set on every governance event:

| Attribute | Value |
|---|---|
| `agent.id` | Agent identifier |
| `agent.department` | Department label |
| `agent.type` | Framework label (e.g. `maf`) |
| `governance.decision` | `allow` / `deny` / `redact` / `require_approval` |
| `policy.matched` | Name of the rule that fired (empty string if none matched) |
| `governance.severity` | `low` / `medium` / `high` / `critical` |
| `governance.alert` | `true` / `false` |

---

## How it works

Kshetra does a soft import of `opentelemetry-api` at module load time. If the package is absent, all OTel paths are silently skipped and `govern()` behaves identically. If the package is present, every `PolicyEvaluator.evaluate()` call is wrapped in a span.

**The `govern()` call itself requires no OTel-specific parameters.** Configure your `TracerProvider` (via `configure_azure_monitor`, `trace.set_tracer_provider`, or `ddtrace-run`) before or after importing `kshetra` — tracers are lazy proxies and pick up the active provider at span creation time.

---

## Azure Monitor / Application Insights

**Install:**

```bash
pip install azure-monitor-opentelemetry opentelemetry-api
```

**Configure (call once at startup):**

```python
import os
from azure.monitor.opentelemetry import configure_azure_monitor
from kshetra import govern

configure_azure_monitor(
    connection_string=os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"]
)

agent = govern(your_agent, policy="./policies/")
```

Governance events appear as custom dependency spans in the Application Insights transaction search. Filter by `customDimensions.governance.decision` to find denied or redacted actions.

**KQL query — governance decisions:**

```kusto
dependencies
| where name == "kshetra.governance.evaluate"
| project timestamp,
          decision = customDimensions["governance.decision"],
          policy   = customDimensions["policy.matched"],
          severity = customDimensions["governance.severity"],
          agent    = customDimensions["agent.id"]
| order by timestamp desc
```

**KQL query — violations only:**

```kusto
dependencies
| where name == "kshetra.governance.evaluate"
    and tostring(customDimensions["governance.decision"]) in ("deny", "require_approval")
| summarize count() by bin(timestamp, 1h), tostring(customDimensions["policy.matched"])
| order by timestamp desc
```

**Dashboard deep-link** (makes trace IDs in the Kshetra Audit Log clickable):

```bash
VITE_OTEL_DEEP_LINK_TEMPLATE=https://portal.azure.com/#blade/AppInsightsExtension/TransactionBlade/resourceGroup/YOUR_RG/source/LogsBlade/transactionId={trace_id}
```

---

## Google Cloud Trace

**Install:**

```bash
pip install opentelemetry-exporter-gcp-trace opentelemetry-sdk
```

**Configure:**

```python
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter
from kshetra import govern

provider = TracerProvider()
provider.add_span_processor(BatchSpanProcessor(CloudTraceSpanExporter()))
trace.set_tracer_provider(provider)

agent = govern(your_agent, policy="./policies/")
```

View governance spans in the Cloud Trace Explorer, filtered on the `kshetra.decision` attribute.

**Dashboard deep-link:**

```bash
VITE_OTEL_DEEP_LINK_TEMPLATE=https://console.cloud.google.com/traces/list?project=YOUR_PROJECT&tid={trace_id}
```

---

## Datadog

**Install:**

```bash
pip install ddtrace opentelemetry-api
```

**Configure:**

Run your application with the Datadog tracer — `ddtrace` auto-patches most frameworks:

```bash
ddtrace-run python your_agent_app.py
```

Or configure programmatically:

```python
from ddtrace.opentelemetry import TracerProvider
from opentelemetry import trace
from kshetra import govern

trace.set_tracer_provider(TracerProvider())

agent = govern(your_agent, policy="./policies/")
```

Governance decisions appear as span tags (`governance.decision`, `policy.matched`, `governance.severity`) on the active Datadog span.

**Dashboard deep-link:**

```bash
VITE_OTEL_DEEP_LINK_TEMPLATE=https://app.datadoghq.com/apm/trace/{trace_id}
```

---

## Grafana / Tempo (OTLP gRPC)

**Install:**

```bash
pip install opentelemetry-sdk opentelemetry-exporter-otlp-proto-grpc
```

**Configure:**

```python
import os
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from kshetra import govern

provider = TracerProvider()
provider.add_span_processor(
    BatchSpanProcessor(
        OTLPSpanExporter(endpoint=os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"])
    )
)
trace.set_tracer_provider(provider)

agent = govern(your_agent, policy="./policies/")
```

Governance spans appear in Grafana Tempo with service name `kshetra-governance`. Use TraceQL to filter:

```
{ .governance.decision = "deny" }
{ .policy.matched = "block-prompt-injection" }
{ .governance.alert = true }
```

**Dashboard deep-link:**

```bash
VITE_OTEL_DEEP_LINK_TEMPLATE=https://grafana.example.com/explore?orgId=1&left={"datasource":"tempo","queries":[{"query":"{trace_id}"}]}
```

---

## Trace ID in the Audit Log

When `VITE_OTEL_DEEP_LINK_TEMPLATE` is set in the frontend environment, the `trace_id` column in the Audit Log becomes a clickable link. The `{trace_id}` placeholder is substituted per row with the actual trace ID from the audit event.

Set this variable in your frontend `.env` or in the `react` service environment in `docker-compose.yml`.
