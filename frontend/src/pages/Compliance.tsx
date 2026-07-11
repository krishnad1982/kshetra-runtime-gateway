import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchComplianceReport, downloadEvidencePack } from "../api";

type Framework = "owasp_llm" | "eu_ai_act" | "hipaa" | "soc2";

const FW_LABELS: Record<Framework, string> = {
  owasp_llm: "OWASP LLM",
  eu_ai_act: "EU AI Act",
  hipaa: "HIPAA",
  soc2: "SOC 2",
};

const STATUS_COLORS: Record<string, string> = {
  pass: "bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300",
  fail: "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300",
  warning: "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/40 dark:text-yellow-300",
  na: "bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-400",
};

function StatusBadge({ status }: { status: string }) {
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full font-semibold uppercase ${STATUS_COLORS[status] ?? STATUS_COLORS.na}`}>
      {status}
    </span>
  );
}

function PassRateGauge({ summary }: { summary: any }) {
  const total = (summary?.pass ?? 0) + (summary?.fail ?? 0) + (summary?.warning ?? 0) + (summary?.na ?? 0);
  const pct = total > 0 ? Math.round(((summary?.pass ?? 0) / total) * 100) : 0;
  const color = pct >= 80 ? "text-green-600 dark:text-green-400" : pct >= 60 ? "text-yellow-600 dark:text-yellow-400" : "text-red-600 dark:text-red-400";
  return (
    <div className="flex items-center gap-3">
      <span className={`text-3xl font-bold ${color}`}>{pct}%</span>
      <div className="text-xs text-gray-500 dark:text-gray-400 space-y-0.5">
        <div>Pass: <span className="font-semibold text-green-600 dark:text-green-400">{summary?.pass ?? 0}</span></div>
        <div>Warn: <span className="font-semibold text-yellow-600 dark:text-yellow-400">{summary?.warning ?? 0}</span></div>
        <div>Fail: <span className="font-semibold text-red-600 dark:text-red-400">{summary?.fail ?? 0}</span></div>
      </div>
    </div>
  );
}

function DeadlineCountdown({ days }: { days: number }) {
  const urgent = days < 30;
  return (
    <div className={`rounded-lg px-4 py-3 text-sm border ${urgent ? "bg-red-50 dark:bg-red-900/20 border-red-300 dark:border-red-700 text-red-700 dark:text-red-300" : "bg-blue-50 dark:bg-blue-900/20 border-blue-200 dark:border-blue-800 text-blue-700 dark:text-blue-300"}`}>
      EU AI Act enforcement deadline (Aug 1, 2026):
      <span className="ml-2 font-bold">{days} days remaining</span>
    </div>
  );
}

export default function Compliance() {
  const [fw, setFw] = useState<Framework>("eu_ai_act");
  const [downloading, setDownloading] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ["compliance-report", fw],
    queryFn: () => fetchComplianceReport({ framework: fw }),
  });

  const controls: any[] = data?.frameworks?.[fw] ?? [];
  const summary = data?.summary;
  const daysToDeadline = data?.days_to_deadline;
  const unavailable = data?.status === "unavailable";

  async function handleDownload() {
    setDownloading(true);
    try {
      const pack = await downloadEvidencePack();
      const blob = new Blob([JSON.stringify(pack, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `kshetra-evidence-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } finally {
      setDownloading(false);
    }
  }

  const tabCls = (active: boolean) =>
    `px-4 py-2 text-sm font-medium rounded-t-lg border-b-2 transition-colors ${
      active
        ? "border-blue-500 text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/20"
        : "border-transparent text-gray-600 dark:text-gray-400 hover:text-gray-900 dark:hover:text-white hover:border-gray-300"
    }`;

  return (
    <div className="p-6 space-y-5">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <h1 className="text-2xl font-bold">Compliance</h1>
        <button
          onClick={handleDownload}
          disabled={downloading}
          className="px-4 py-2 text-sm font-semibold rounded-lg bg-blue-600 hover:bg-blue-700 text-white disabled:opacity-50 transition-colors"
        >
          {downloading ? "Generating…" : "Export Evidence Pack"}
        </button>
      </div>

      {daysToDeadline !== undefined && <DeadlineCountdown days={daysToDeadline} />}

      {unavailable && (
        <div className="text-sm text-yellow-700 bg-yellow-50 dark:bg-yellow-900/20 dark:text-yellow-300 border border-yellow-200 dark:border-yellow-800 rounded-lg px-4 py-3">
          Database unavailable — compliance evaluation requires a live database connection.
        </div>
      )}

      {summary && (
        <div className="bg-white dark:bg-gray-800 rounded-xl border border-gray-200 dark:border-gray-700 p-4">
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-2">Overall Pass Rate</p>
          <PassRateGauge summary={summary} />
        </div>
      )}

      {/* Framework tabs */}
      <div className="border-b border-gray-200 dark:border-gray-700">
        <div className="flex gap-1 flex-wrap">
          {(Object.keys(FW_LABELS) as Framework[]).map((f) => (
            <button key={f} onClick={() => setFw(f)} className={tabCls(fw === f)}>
              {FW_LABELS[f]}
            </button>
          ))}
        </div>
      </div>

      {/* Controls table */}
      {isLoading ? (
        <p className="text-sm text-gray-400">Loading…</p>
      ) : controls.length === 0 ? (
        <p className="text-sm text-gray-400">No controls evaluated.</p>
      ) : (
        <div className="space-y-3">
          {controls.map((c: any) => (
            <div
              key={c.control_id}
              className="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-4"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-mono text-sm font-semibold">{c.control_id}</span>
                    <span className="text-sm text-gray-700 dark:text-gray-300 font-medium">{c.name}</span>
                  </div>
                  <p className="text-xs text-gray-500 dark:text-gray-400 mt-1">{c.description}</p>
                  {c.evidence && Object.keys(c.evidence).length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-x-4 gap-y-0.5">
                      {Object.entries(c.evidence).map(([k, v]) => (
                        <span key={k} className="text-xs text-gray-500 dark:text-gray-400 font-mono">
                          {k}: <span className="font-semibold text-gray-700 dark:text-gray-200">{String(v)}</span>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
                <StatusBadge status={c.status} />
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
