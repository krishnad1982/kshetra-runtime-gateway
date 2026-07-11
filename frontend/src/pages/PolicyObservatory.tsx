import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchPolicyObservatory, fetchDepartments } from "../api";

const REPO_TEMPLATE = import.meta.env.VITE_REPO_LINK_TEMPLATE ?? "";

function repoLink(policyName: string): string | null {
  if (!REPO_TEMPLATE) return null;
  return REPO_TEMPLATE.replace("{policy_name}", encodeURIComponent(policyName));
}

// ── Shared sub-components ─────────────────────────────────────────────────────

function CoverageBar({ covered, total }: { covered: number; total: number }) {
  const pct = total > 0 ? Math.round((covered / total) * 100) : 0;
  const color = pct === 100 ? "bg-green-500" : pct >= 50 ? "bg-blue-500" : "bg-orange-400";
  return (
    <div className="flex items-center gap-2 min-w-[120px]">
      <div className="flex-1 h-1.5 rounded-full bg-gray-200 dark:bg-gray-700 overflow-hidden">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs font-mono text-gray-500 dark:text-gray-400 w-10 text-right">
        {covered}/{total}
      </span>
    </div>
  );
}

function DecisionChip({ decision }: { decision: string }) {
  const cls =
    decision === "deny"
      ? "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300"
      : decision === "redact"
      ? "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/40 dark:text-yellow-300"
      : "bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300";
  return (
    <span className={`text-xs px-1.5 py-0.5 rounded font-medium ${cls}`}>{decision}</span>
  );
}

function EditLink({ policyName }: { policyName: string }) {
  const url = repoLink(policyName);
  if (!url) return null;
  return (
    <a href={url} target="_blank" rel="noreferrer"
       className="text-xs text-blue-500 hover:underline whitespace-nowrap">
      Edit in repo →
    </a>
  );
}

function EmptyRow({ cols, msg }: { cols: number; msg: string }) {
  return (
    <tr>
      <td colSpan={cols} className="px-5 py-8 text-center text-sm text-gray-400 dark:text-gray-500">
        {msg}
      </td>
    </tr>
  );
}

// ── Tab: Policy Coverage ──────────────────────────────────────────────────────

function CoverageTab({ policies, agentsTotal }: { policies: any[]; agentsTotal: number }) {
  return (
    <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-sm overflow-hidden">
      <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-700 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">
          Policy Coverage — {agentsTotal} agent{agentsTotal !== 1 ? "s" : ""} in scope
        </h2>
        <span className="text-xs text-gray-400 dark:text-gray-500">
          {policies.length} polic{policies.length !== 1 ? "ies" : "y"} observed
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 dark:bg-gray-700/50">
            <tr>
              <th className="text-left px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Policy</th>
              <th className="text-left px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Decision</th>
              <th className="text-left px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400 min-w-[180px]">Agent coverage</th>
              <th className="text-right px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Uncovered agents</th>
              <th className="text-right px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
            {policies.length === 0
              ? <EmptyRow cols={5} msg="No policies observed in this window." />
              : policies.map((p: any) => {
                  const uncovered = agentsTotal - p.agents_with_policy;
                  return (
                    <tr key={p.name} className="hover:bg-gray-50 dark:hover:bg-gray-700/30">
                      <td className="px-5 py-3 font-mono text-xs font-medium max-w-[220px] truncate">{p.name}</td>
                      <td className="px-4 py-3"><DecisionChip decision={p.decision} /></td>
                      <td className="px-4 py-3">
                        <CoverageBar covered={p.agents_with_policy} total={agentsTotal} />
                      </td>
                      <td className="px-4 py-3 text-right text-xs font-mono">
                        {uncovered > 0
                          ? <span className="text-orange-500">{uncovered} missing</span>
                          : <span className="text-green-500">✓ Full</span>
                        }
                      </td>
                      <td className="px-4 py-3 text-right"><EditLink policyName={p.name} /></td>
                    </tr>
                  );
                })
            }
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ── Tab: Policy Effectiveness ─────────────────────────────────────────────────

function EffectivenessTab({ policies }: { policies: any[] }) {
  const sorted = [...policies].sort((a, b) => (b.fires_today ?? 0) - (a.fires_today ?? 0));
  const maxFires = Math.max(1, ...sorted.map((p) => p.fires_today ?? 0));

  return (
    <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-sm overflow-hidden">
      <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-700">
        <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">Policy Effectiveness</h2>
        <p className="text-xs text-gray-400 dark:text-gray-500 mt-0.5">
          How often each policy fires. Policies with zero fires today may be stale or redundant.
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-gray-50 dark:bg-gray-700/50">
            <tr>
              <th className="text-left px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Policy</th>
              <th className="text-left px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Decision</th>
              <th className="text-left px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400 min-w-[160px]">Fires today</th>
              <th className="text-right px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Total fires</th>
              <th className="text-right px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Last fired</th>
              <th className="text-right px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400"></th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
            {sorted.length === 0
              ? <EmptyRow cols={6} msg="No policies observed in this window." />
              : sorted.map((p: any) => {
                  const firesToday = p.fires_today ?? 0;
                  const barPct = Math.round((firesToday / maxFires) * 100);
                  const isActive = firesToday > 0;
                  return (
                    <tr key={p.name} className="hover:bg-gray-50 dark:hover:bg-gray-700/30">
                      <td className="px-5 py-3 font-mono text-xs font-medium max-w-[220px] truncate">{p.name}</td>
                      <td className="px-4 py-3"><DecisionChip decision={p.decision} /></td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <div className="w-24 h-1.5 rounded-full bg-gray-200 dark:bg-gray-700 overflow-hidden">
                            <div
                              className={`h-full rounded-full ${isActive ? "bg-blue-500" : "bg-gray-300 dark:bg-gray-600"}`}
                              style={{ width: `${barPct}%` }}
                            />
                          </div>
                          <span className={`font-mono text-xs ${isActive ? "" : "text-gray-400 dark:text-gray-500"}`}>
                            {firesToday.toLocaleString()}
                          </span>
                          {!isActive && (
                            <span className="text-xs text-gray-400 dark:text-gray-500">(idle)</span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-xs text-gray-500 dark:text-gray-400">
                        {(p.total_fires ?? 0).toLocaleString()}
                      </td>
                      <td className="px-4 py-3 text-right text-xs text-gray-400 dark:text-gray-500">
                        {p.last_fired ? new Date(p.last_fired).toLocaleString() : "Never"}
                      </td>
                      <td className="px-4 py-3 text-right"><EditLink policyName={p.name} /></td>
                    </tr>
                  );
                })
            }
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ── Tab: Version Drift ────────────────────────────────────────────────────────

function VersionDriftTab({ drift, agentsTotal }: { drift: any[]; agentsTotal: number }) {
  const hasDrift = drift.length > 1;
  const latest = drift[0]?.policy_version ?? null;

  return (
    <div className="space-y-4">
      {!hasDrift ? (
        <div className="rounded-xl border border-green-200 dark:border-green-800 bg-green-50 dark:bg-green-900/20 px-5 py-4">
          <p className="text-sm font-medium text-green-800 dark:text-green-300">
            ✓ All agents are on the same policy package version
            {latest && latest !== "(unset)" && (
              <span className="ml-2 font-mono font-normal">{latest}</span>
            )}
          </p>
        </div>
      ) : (
        <div className="rounded-xl border border-yellow-200 dark:border-yellow-800 bg-yellow-50 dark:bg-yellow-900/20 px-5 py-4">
          <p className="text-sm font-medium text-yellow-800 dark:text-yellow-300">
            ⚠ {drift.length} policy package versions detected across {agentsTotal} agents.
            Agents should all be upgraded to <span className="font-mono">{latest}</span>.
          </p>
          <p className="text-xs text-yellow-700 dark:text-yellow-400 mt-1">
            Bump the <code className="font-mono bg-yellow-100 dark:bg-yellow-900/60 px-1 rounded">kshetra-policies-*</code> version
            in requirements.txt and redeploy to fix drift.
          </p>
        </div>
      )}

      <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-sm overflow-hidden">
        <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-700">
          <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">Version Distribution</h2>
        </div>
        {drift.length === 0 ? (
          <p className="px-5 py-4 text-sm text-gray-400 dark:text-gray-500">
            No policy_version data in this window. Agents need kshetra ≥ M9 SDK.
          </p>
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-gray-50 dark:bg-gray-700/50">
              <tr>
                <th className="text-left px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Policy version</th>
                <th className="text-left px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400 min-w-[180px]">Agents on this version</th>
                <th className="text-right px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
              {drift.map((d: any, i: number) => {
                const isLatest = i === 0;
                const barPct = agentsTotal > 0 ? Math.round((d.agent_count / agentsTotal) * 100) : 0;
                return (
                  <tr key={d.policy_version} className="hover:bg-gray-50 dark:hover:bg-gray-700/30">
                    <td className="px-5 py-3 font-mono text-xs font-medium">{d.policy_version}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <div className="w-32 h-1.5 rounded-full bg-gray-200 dark:bg-gray-700 overflow-hidden">
                          <div
                            className={`h-full rounded-full ${isLatest ? "bg-green-500" : "bg-orange-400"}`}
                            style={{ width: `${barPct}%` }}
                          />
                        </div>
                        <span className="font-mono text-xs text-gray-600 dark:text-gray-300">
                          {d.agent_count} agent{d.agent_count !== 1 ? "s" : ""}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right">
                      {isLatest
                        ? <span className="text-xs font-medium text-green-600 dark:text-green-400">✓ Latest</span>
                        : <span className="text-xs font-medium text-orange-500">Outdated — upgrade</span>
                      }
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

// ── Tab: Coverage Gaps ────────────────────────────────────────────────────────

function GapsTab({ gaps }: { gaps: any[] }) {
  return (
    <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-sm overflow-hidden">
      <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-700">
        <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">
          Coverage Gaps
          {gaps.length > 0 && (
            <span className="ml-2 text-xs px-1.5 py-0.5 rounded-full bg-orange-100 text-orange-700 dark:bg-orange-900/40 dark:text-orange-300">
              {gaps.length} agent{gaps.length !== 1 ? "s" : ""} ungoverned
            </span>
          )}
        </h2>
        <p className="text-xs text-gray-400 dark:text-gray-500 mt-0.5">
          Agents that sent events but never matched any policy — they have no governance.
        </p>
      </div>
      {gaps.length === 0 ? (
        <p className="px-5 py-4 text-sm text-green-600 dark:text-green-400">
          ✓ All active agents have at least one observed policy.
        </p>
      ) : (
        <table className="w-full text-sm">
          <thead className="bg-gray-50 dark:bg-gray-700/50">
            <tr>
              <th className="text-left px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Agent ID</th>
              <th className="text-left px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Department</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
            {gaps.map((g: any) => (
              <tr key={g.agent_id} className="hover:bg-gray-50 dark:hover:bg-gray-700/30">
                <td className="px-5 py-2.5 font-mono text-xs">{g.agent_id}</td>
                <td className="px-5 py-2.5 text-xs text-gray-500 dark:text-gray-400 capitalize">{g.department}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

type Tab = "coverage" | "effectiveness" | "drift" | "gaps";

const TABS: { id: Tab; label: string }[] = [
  { id: "coverage",       label: "Policy Coverage" },
  { id: "effectiveness",  label: "Effectiveness" },
  { id: "drift",          label: "Version Drift" },
  { id: "gaps",           label: "Coverage Gaps" },
];

const selectCls =
  "text-sm border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-1.5 bg-white dark:bg-gray-800 text-gray-900 dark:text-white";

export default function PolicyObservatory() {
  const [tab, setTab] = useState<Tab>("coverage");
  const [department, setDepartment] = useState("");
  const [days, setDays] = useState(7);

  const { data: deptData } = useQuery({ queryKey: ["departments"], queryFn: fetchDepartments });
  const departments: any[] = deptData?.departments ?? [];

  const { data, isLoading } = useQuery({
    queryKey: ["policy-observatory", department, days],
    queryFn: () => fetchPolicyObservatory({ department: department || undefined, days }),
  });

  const policies: any[] = data?.policies ?? [];
  const gaps: any[] = data?.coverage_gaps ?? [];
  const drift: any[] = data?.version_drift ?? [];
  const agentsTotal: number = data?.agents_total ?? 0;
  const hasDrift = drift.length > 1;
  const hasGaps = gaps.length > 0;

  return (
    <div className="p-6">
      {/* Header */}
      <div className="flex items-start justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold">Policy Observatory</h1>
          <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
            Read-only view derived from the event stream — policies live in your agent repos.
          </p>
        </div>
        <div className="flex gap-3 mt-1">
          <select value={department} onChange={(e) => setDepartment(e.target.value)} className={selectCls}>
            <option value="">All departments</option>
            {departments.map((d: any) => (
              <option key={d.id} value={d.id}>{d.name}</option>
            ))}
          </select>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))} className={selectCls}>
            <option value={1}>Last 24h</option>
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
          </select>
        </div>
      </div>

      {/* Tab bar */}
      <div className="flex gap-1 mb-6 border-b border-gray-200 dark:border-gray-700">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`px-4 py-2 text-sm font-medium border-b-2 transition-colors -mb-px ${
              tab === t.id
                ? "border-blue-600 text-blue-600 dark:border-blue-400 dark:text-blue-400"
                : "border-transparent text-gray-500 hover:text-gray-800 dark:text-gray-400 dark:hover:text-gray-200"
            }`}
          >
            {t.label}
            {t.id === "drift" && hasDrift && (
              <span className="ml-1.5 inline-flex items-center justify-center w-4 h-4 rounded-full bg-orange-400 text-white text-[10px] font-bold">!</span>
            )}
            {t.id === "gaps" && hasGaps && (
              <span className="ml-1.5 inline-flex items-center justify-center min-w-[1rem] h-4 px-1 rounded-full bg-orange-400 text-white text-[10px] font-bold">
                {gaps.length}
              </span>
            )}
          </button>
        ))}
      </div>

      {isLoading ? (
        <p className="text-gray-500 dark:text-gray-400">Loading…</p>
      ) : (
        <>
          {tab === "coverage"      && <CoverageTab policies={policies} agentsTotal={agentsTotal} />}
          {tab === "effectiveness" && <EffectivenessTab policies={policies} />}
          {tab === "drift"         && <VersionDriftTab drift={drift} agentsTotal={agentsTotal} />}
          {tab === "gaps"          && <GapsTab gaps={gaps} />}
        </>
      )}
    </div>
  );
}
