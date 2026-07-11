import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { fetchHealth, createDSN } from "../api";

type Step = 1 | 2 | 3;

type HealthStatus = {
  status: string;
  postgres: string;
  redis: string;
};

type DSNResult = {
  api_key: string;
  dsn: string;
  team: string;
};

function StepIndicator({ current }: { current: Step }) {
  const steps = [
    { n: 1, label: "Health check" },
    { n: 2, label: "Generate DSN" },
    { n: 3, label: "Integrate" },
  ];
  return (
    <div className="flex items-center gap-0 mb-8">
      {steps.map((s, i) => (
        <div key={s.n} className="flex items-center">
          <div
            className={`flex items-center justify-center w-8 h-8 rounded-full text-sm font-bold transition-colors ${
              current === s.n
                ? "bg-blue-600 text-white"
                : current > s.n
                ? "bg-green-500 text-white"
                : "bg-gray-200 dark:bg-gray-700 text-gray-500 dark:text-gray-400"
            }`}
          >
            {current > s.n ? "✓" : s.n}
          </div>
          <span
            className={`ml-2 text-sm font-medium ${
              current === s.n
                ? "text-blue-600 dark:text-blue-400"
                : current > s.n
                ? "text-green-600 dark:text-green-400"
                : "text-gray-400 dark:text-gray-500"
            }`}
          >
            {s.label}
          </span>
          {i < steps.length - 1 && (
            <div className="w-12 h-px bg-gray-300 dark:bg-gray-600 mx-3" />
          )}
        </div>
      ))}
    </div>
  );
}

function StatusDot({ ok }: { ok: boolean }) {
  return (
    <span
      className={`inline-block w-2.5 h-2.5 rounded-full mr-2 ${
        ok ? "bg-green-500" : "bg-red-500"
      }`}
    />
  );
}

function CopyBlock({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);

  function copy() {
    navigator.clipboard.writeText(value).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  }

  return (
    <div className="relative mt-2">
      <pre className="bg-gray-900 text-green-400 text-xs rounded-lg px-4 py-3 overflow-x-auto whitespace-pre-wrap break-all pr-16">
        {value}
      </pre>
      <button
        onClick={copy}
        className="absolute top-2 right-2 text-xs px-2 py-1 rounded bg-gray-700 text-gray-300 hover:bg-gray-600 transition-colors"
      >
        {copied ? "Copied!" : "Copy"}
      </button>
    </div>
  );
}

// ── Step 1: Health check ──────────────────────────────────────────────────────

function Step1({ onNext }: { onNext: () => void }) {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function checkHealth() {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchHealth();
      setHealth(data);
    } catch {
      setError("Could not reach the backend. Is the stack running? Try: make dev");
    } finally {
      setLoading(false);
    }
  }

  const allOk =
    health?.status === "ok" &&
    health?.postgres === "ok" &&
    health?.redis === "ok";

  return (
    <div>
      <h2 className="text-lg font-semibold mb-1">Step 1 — Health check</h2>
      <p className="text-sm text-gray-500 dark:text-gray-400 mb-5">
        Verify the backend, database, and cache are all reachable before generating a key.
      </p>

      {!health && !loading && (
        <button
          onClick={checkHealth}
          className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 transition-colors"
        >
          Run health check
        </button>
      )}

      {loading && (
        <p className="text-sm text-gray-400 dark:text-gray-500">Checking…</p>
      )}

      {error && (
        <div className="rounded-lg bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 px-4 py-3 text-sm text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {health && (
        <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 px-5 py-4 space-y-2 mb-5">
          <div className="flex items-center text-sm">
            <StatusDot ok={health.status === "ok"} />
            <span className="font-medium">Backend</span>
            <span className="ml-auto text-gray-400 dark:text-gray-500 capitalize">
              {health.status}
            </span>
          </div>
          <div className="flex items-center text-sm">
            <StatusDot ok={health.postgres === "ok"} />
            <span className="font-medium">PostgreSQL</span>
            <span className="ml-auto text-gray-400 dark:text-gray-500 capitalize">
              {health.postgres}
            </span>
          </div>
          <div className="flex items-center text-sm">
            <StatusDot ok={health.redis === "ok"} />
            <span className="font-medium">Redis</span>
            <span className="ml-auto text-gray-400 dark:text-gray-500 capitalize">
              {health.redis}
            </span>
          </div>
        </div>
      )}

      {health && !allOk && (
        <p className="text-sm text-red-600 dark:text-red-400 mb-4">
          One or more services are unhealthy. Fix the issue before continuing.
        </p>
      )}

      {health && allOk && (
        <button
          onClick={onNext}
          className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 transition-colors"
        >
          Continue →
        </button>
      )}
    </div>
  );
}

// ── Step 2: Generate DSN ──────────────────────────────────────────────────────

function Step2({
  onNext,
  onDSN,
}: {
  onNext: () => void;
  onDSN: (result: DSNResult) => void;
}) {
  const [team, setTeam] = useState("");
  const [result, setResult] = useState<DSNResult | null>(null);

  const mutation = useMutation({
    mutationFn: () => createDSN(team.trim()),
    onSuccess: (data) => {
      setResult(data);
      onDSN(data);
    },
  });

  return (
    <div>
      <h2 className="text-lg font-semibold mb-1">Step 2 — Generate DSN</h2>
      <p className="text-sm text-gray-500 dark:text-gray-400 mb-5">
        Create a scoped API key for your team. The DSN is used by the{" "}
        <code className="text-xs bg-gray-100 dark:bg-gray-700 px-1 rounded">govern()</code>{" "}
        SDK and the collector sidecar.
      </p>

      {!result && (
        <div className="flex gap-3 mb-5">
          <input
            type="text"
            placeholder="Team name (e.g. data-science)"
            value={team}
            onChange={(e) => setTeam(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && team.trim() && mutation.mutate()}
            className="flex-1 text-sm border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-2 bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <button
            onClick={() => mutation.mutate()}
            disabled={!team.trim() || mutation.isPending}
            className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 disabled:opacity-50 transition-colors"
          >
            {mutation.isPending ? "Generating…" : "Generate"}
          </button>
        </div>
      )}

      {mutation.isError && (
        <div className="rounded-lg bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 px-4 py-3 text-sm text-red-700 dark:text-red-300 mb-4">
          Failed to generate DSN. Check that the backend is running and your role allows key creation.
        </div>
      )}

      {result && (
        <div className="space-y-4 mb-5">
          <div className="rounded-xl border border-green-200 dark:border-green-800 bg-green-50 dark:bg-green-900/20 px-4 py-3 text-sm text-green-800 dark:text-green-300 font-medium">
            ✓ DSN created for team "{result.team}"
          </div>
          <div>
            <p className="text-xs font-medium text-gray-500 dark:text-gray-400 mb-1">API Key</p>
            <CopyBlock value={result.api_key} />
          </div>
          <div>
            <p className="text-xs font-medium text-gray-500 dark:text-gray-400 mb-1">DSN URL</p>
            <CopyBlock value={result.dsn} />
          </div>
          <p className="text-xs text-gray-400 dark:text-gray-500">
            Store the API key securely — it cannot be retrieved again after leaving this page.
          </p>
        </div>
      )}

      {result && (
        <button
          onClick={onNext}
          className="px-4 py-2 bg-blue-600 text-white rounded-lg text-sm font-medium hover:bg-blue-700 transition-colors"
        >
          Continue →
        </button>
      )}
    </div>
  );
}

// ── Step 3: Integrate ─────────────────────────────────────────────────────────

type LangTab = "python" | "env";

function Step3({ dsn }: { dsn: DSNResult | null }) {
  const [tab, setTab] = useState<LangTab>("python");

  const dsnValue = dsn?.dsn ?? "https://<your-api-key>@localhost:8000/api/v1/ingest";

  const pythonSnippet = `import os
from kshetra import govern

# Set KSHETRA_DSN in your environment or .env file
# KSHETRA_DSN=${dsnValue}

agent = govern(your_existing_agent)
# Every action now flows through policy evaluation and is audited`;

  const envSnippet = `# Add to your .env file or deployment environment
KSHETRA_DSN=${dsnValue}`;

  const tabCls = (t: LangTab) =>
    `px-3 py-1.5 text-xs font-medium rounded-t-lg transition-colors ${
      tab === t
        ? "bg-gray-900 text-green-400"
        : "bg-gray-200 dark:bg-gray-700 text-gray-600 dark:text-gray-400 hover:bg-gray-300 dark:hover:bg-gray-600"
    }`;

  return (
    <div>
      <h2 className="text-lg font-semibold mb-1">Step 3 — Integrate</h2>
      <p className="text-sm text-gray-500 dark:text-gray-400 mb-5">
        Add the DSN to your agent project and wrap your agent with{" "}
        <code className="text-xs bg-gray-100 dark:bg-gray-700 px-1 rounded">govern()</code>.
      </p>

      <div className="mb-4">
        <p className="text-xs font-medium text-gray-500 dark:text-gray-400 mb-2">
          Install the SDK
        </p>
        <CopyBlock value="pip install agent-governance-toolkit-core[full]" />
      </div>

      <div>
        <p className="text-xs font-medium text-gray-500 dark:text-gray-400 mb-1">
          Wrap your agent
        </p>
        <div className="flex gap-1 mb-0">
          <button className={tabCls("python")} onClick={() => setTab("python")}>
            Python
          </button>
          <button className={tabCls("env")} onClick={() => setTab("env")}>
            .env
          </button>
        </div>
        {tab === "python" && <CopyBlock value={pythonSnippet} />}
        {tab === "env" && <CopyBlock value={envSnippet} />}
      </div>

      <div className="mt-6 rounded-xl border border-blue-200 dark:border-blue-800 bg-blue-50 dark:bg-blue-900/20 px-4 py-3 text-sm text-blue-700 dark:text-blue-300">
        Events will appear in the{" "}
        <a href="/audit" className="underline font-medium">
          Audit Log
        </a>{" "}
        within seconds of your first agent action.
      </div>
    </div>
  );
}

// ── Main wizard ───────────────────────────────────────────────────────────────

export default function SetupWizard() {
  const [step, setStep] = useState<Step>(1);
  const [dsn, setDSN] = useState<DSNResult | null>(null);

  return (
    <div className="p-6 max-w-2xl mx-auto">
      <div className="mb-6">
        <h1 className="text-2xl font-bold">Setup</h1>
        <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
          Get Kshetra connected to your agent in three steps.
        </p>
      </div>

      <StepIndicator current={step} />

      <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-sm px-6 py-6">
        {step === 1 && <Step1 onNext={() => setStep(2)} />}
        {step === 2 && (
          <Step2
            onNext={() => setStep(3)}
            onDSN={(result) => setDSN(result)}
          />
        )}
        {step === 3 && <Step3 dsn={dsn} />}
      </div>

      {step > 1 && (
        <button
          onClick={() => setStep((s) => (s > 1 ? ((s - 1) as Step) : s))}
          className="mt-3 text-xs text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300 transition-colors"
        >
          ← Back
        </button>
      )}
    </div>
  );
}
