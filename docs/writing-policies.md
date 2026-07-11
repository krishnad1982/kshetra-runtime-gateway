# Writing Policies

Policies are YAML files in your `policies/` directory. The SDK loads them when `govern()` is called (at process startup). Restart your agent process to apply changes.

---

## Policy structure

```yaml
- name: block-prompt-injection          # unique identifier (kebab-case)
  description: Human-readable note      # optional
  trigger: prompt                       # when to intercept (see Triggers below)
  condition:                            # what to match (all conditions must pass)
    content_matches: "(ignore previous instructions|jailbreak)"
  action: deny                          # what to do on match (see Actions below)
  severity: critical                    # low | medium | high | critical
  alert: true                           # send webhook + show badge in dashboard
```

The `policies` key wrapper is optional — both formats work:

```yaml
# With wrapper key
policies:
  - name: my-policy
    ...

# Without wrapper key (preferred)
- name: my-policy
  ...
```

---

## Triggers

| Trigger | Intercepts |
|---|---|
| `prompt` | The input sent to `agent.run()` |
| `response` | The text returned by the agent after it runs |
| `tool_call` | Any agent tool invocation |
| `file_read` | File read operations |
| `file_write` | File write operations |
| `http_request` | Outbound HTTP calls |
| `memory_read` | Agent memory reads |
| `memory_write` | Agent memory writes |
| `any` / `*` | Every action type |

> **Response-tier rules** (`trigger: response`) run after the agent executes. A `redact` action on a response rule scrubs the output text before it is returned to the caller — the agent runs, but PII is removed from what the caller sees.

---

## Actions

| Action | Effect |
|---|---|
| `allow` | Permit the action and continue |
| `deny` | Block the action; raise `PermissionError` to the caller — agent does not run |
| `redact` | Scrub matched PII from the payload or response; execution continues with the cleaned text |
| `require_approval` | Route to human review; see below |

### Priority order (within a tier)

When multiple rules match, the most restrictive action wins:

```
DENY > REQUIRE_APPROVAL > REDACT > ALLOW
```

A DENY at any tier (org / department / agent) overrides everything else.

---

## Actions — require_approval

```yaml
- name: require-approval-sensitive-region
  trigger: prompt
  condition:
    content_matches: "(war zone|conflict zone|military base)"
  action: require_approval
  severity: high
  alert: true
```

Two patterns for handling approval in code:

**Pattern A — post-hoc** (default, `gate_approvals=False`): The agent runs immediately; the approval record is created for auditors to review after the fact.

**Pattern B — gate** (`gate_approvals=True`): The agent is held until a reviewer approves. See [getting-started.md](getting-started.md) for the full code example.

---

## Conditions

All conditions in a single policy rule must match for the rule to fire. Multiple conditions act as AND.

### content_matches

Matches a regex against the action payload (prompt text, tool argument, response text, etc.).

```yaml
condition:
  content_matches: "(\d{3}-\d{2}-\d{4}|passport number)"
```

**Built-in named pattern sets** — use the name instead of writing a regex:

| Name | Detects |
|---|---|
| `pii_patterns` | SSN (`\d{3}-\d{2}-\d{4}`), credit card (16-digit), email, phone number |
| `phi_patterns` | Patient records, diagnoses, DOB, medical record numbers |
| `credential_patterns` | Passwords, API keys, private keys, GitHub PATs (`ghp_*`) |
| `financial_data_patterns` | Card numbers, IBAN, SWIFT/BIC codes |
| `prompt_injection_patterns` | Common jailbreak phrases (ignore instructions, system override, …) |

```yaml
condition:
  content_matches: pii_patterns    # use the set name directly
```

### tool_matches / tool_not_in

```yaml
# Deny any tool whose name matches the regex
condition:
  tool_matches: "^(sudo|su|runas|chmod|chown)$"

# Deny any tool NOT in the approved list
condition:
  tool_not_in:
    - search_web
    - read_file
    - get_weather
```

`tool_not_in` also accepts an env-var placeholder (CSV list):

```yaml
condition:
  tool_not_in: "${APPROVED_TOOLS}"
```

### path_matches

```yaml
condition:
  path_matches: "^(/etc/passwd|/etc/shadow|\\.env|.*\\.pem|.*\\.key)$"
```

### url_not_in

Block HTTP requests to any domain not in the allowlist:

```yaml
condition:
  url_not_in: "${APPROVED_DOMAINS}"   # env var: "https://api.openai.com,https://graph.microsoft.com"
```

Or inline:

```yaml
condition:
  url_not_in:
    - "https://api.openai.com"
    - "https://graph.microsoft.com"
```

### rate_limit

Block an agent once it exceeds N actions per minute. Uses an in-process sliding window (falls back to Redis if configured).

```yaml
condition:
  rate_limit:
    max_per_minute: 10
    scope: agent_id     # or: department
```

### data_classification

```yaml
condition:
  data_classification: "restricted"
```

### audit_fields_missing

Fires when the required audit fields (`agent_id`, `action_type`, `intercepted_at`) are absent:

```yaml
condition:
  audit_fields_missing: true
```

### amount_exceeds

For financial actions that carry an `amount` field:

```yaml
condition:
  amount_exceeds: 10000
```

---

## Three-tier policy hierarchy

Policies are loaded from three tiers. Place files in the layout below — more specific tiers override broader ones.

```
policies/
├── *.yaml                          # Tier 1 — org-wide, applies to all agents
├── departments/
│   ├── finance/
│   │   └── trading.yaml            # Tier 2 — finance department only
│   └── engineering/
│       └── devtools.yaml
└── agents/
    └── PaymentAgent/
        └── overrides.yaml          # Tier 3 — this specific agent only
```

**Resolution:** DENY wins across all tiers. For non-deny results, Tier 3 takes precedence over Tier 2, Tier 2 over Tier 1.

---

## OPA Rego policies (advanced)

Place `.rego` files alongside your YAML policies. The evaluator picks them up automatically.

```rego
# policies/agents/MyAgent/financial-guard.rego
package kshetra

default allow = false

allow {
    input.action_type == "tool_call"
    input.amount <= 10000
}
```

---

## Cedar policies (advanced)

Place `.cedar` files alongside your YAML policies.

```cedar
permit(
    principal == Agent::"TravelAgent",
    action == Action::"tool_call",
    resource == Resource::"search_web"
);
```

---

## Policy bundles included

| File | Use case |
|---|---|
| `policies/baseline.yaml` | PII redaction, file access guards, privilege escalation, rate limits |
| `policies/financial-services.yaml` | SOX controls, trading restrictions, financial data guards |
| `policies/healthcare.yaml` | HIPAA guards — PHI detection, access logging |
| `policies/general-enterprise.yaml` | DLP, credential detection, audit completeness |

---

## Complete example — travel agent policies

```yaml
# Allow standard queries
- name: allow-tourist-spot-queries
  trigger: prompt
  condition:
    content_matches: "(tourist|places|visit|travel|recommend)"
  action: allow
  severity: low

# Deny out-of-scope requests
- name: block-out-of-scope
  trigger: prompt
  condition:
    content_matches: "(book a flight|make a reservation|transfer money)"
  action: deny
  severity: medium

# Block prompt injection
- name: block-prompt-injection
  trigger: prompt
  condition:
    content_matches: prompt_injection_patterns
  action: deny
  severity: critical
  alert: true

# Hold sensitive destinations for human review
- name: require-approval-sensitive-region
  trigger: prompt
  condition:
    content_matches: "(war zone|conflict zone|military base)"
  action: require_approval
  severity: high
  alert: true

# Scrub PII from agent responses
- name: redact-pii-in-response
  trigger: response
  condition:
    content_matches: pii_patterns
  action: redact
  severity: high

# Rate limit
- name: rate-limit-requests
  trigger: any
  condition:
    rate_limit:
      max_per_minute: 10
      scope: agent_id
  action: deny
  severity: medium
```
