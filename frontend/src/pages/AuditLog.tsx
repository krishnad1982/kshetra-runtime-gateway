import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchEvents, fetchDepartments } from "../api";
import DecisionBadge from "../components/DecisionBadge";
import SeverityBadge from "../components/SeverityBadge";

const SEVERITIES = ["", "low", "medium", "high", "critical"];
const DECISIONS = ["", "allow", "deny", "redact"];

function exportCsv(events: any[]) {
  const headers = ["timestamp", "agent_id", "action_type", "policy_matched", "decision", "severity", "latency_ms", "department"];
  const rows = events.map((e) => headers.map((h) => JSON.stringify(e[h] ?? "")).join(","));
  const csv = [headers.join(","), ...rows].join("\n");
  const blob = new Blob([csv], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `audit-log-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export default function AuditLog() {
  const [page, setPage] = useState(1);
  const [agentId, setAgentId] = useState("");
  const [severity, setSeverity] = useState("");
  const [decision, setDecision] = useState("");
  const [department, setDepartment] = useState("");

  const { data: deptData } = useQuery({ queryKey: ["departments"], queryFn: fetchDepartments });
  const departments: any[] = deptData?.departments ?? [];

  const filters = {
    page,
    page_size: 50,
    ...(agentId.trim() && { agent_id: agentId.trim() }),
    ...(severity && { severity }),
    ...(decision && { decision }),
    ...(department && { department }),
  };

  const { data, isLoading } = useQuery({
    queryKey: ["events", filters],
    queryFn: () => fetchEvents(filters),
  });

  const events: any[] = data?.events ?? [];
  const total: number = data?.total ?? 0;

  function resetPage() {
    setPage(1);
  }

  const inputCls =
    "px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500";

  return (
    <div className="p-6">
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Audit Log</h1>
        <button
          onClick={() => exportCsv(events)}
          disabled={events.length === 0}
          className="px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-700 disabled:opacity-40 transition-colors"
        >
          Export CSV
        </button>
      </div>

      <div className="flex flex-wrap gap-3 mb-4">
        {/* Department dropdown */}
        <select
          value={department}
          onChange={(e) => { setDepartment(e.target.value); resetPage(); }}
          className={inputCls}
        >
          <option value="">All departments</option>
          {departments.map((d: any) => (
            <option key={d.id} value={d.id}>{d.name}</option>
          ))}
        </select>

        <input
          type="text"
          placeholder="Filter by Agent ID"
          value={agentId}
          onChange={(e) => { setAgentId(e.target.value); resetPage(); }}
          className={inputCls}
        />
        <select
          value={severity}
          onChange={(e) => { setSeverity(e.target.value); resetPage(); }}
          className={inputCls}
        >
          {SEVERITIES.map((s) => (
            <option key={s} value={s}>{s || "All severities"}</option>
          ))}
        </select>
        <select
          value={decision}
          onChange={(e) => { setDecision(e.target.value); resetPage(); }}
          className={inputCls}
        >
          {DECISIONS.map((d) => (
            <option key={d} value={d}>{d || "All decisions"}</option>
          ))}
        </select>
      </div>

      {isLoading ? (
        <p className="text-gray-500 dark:text-gray-400">Loading…</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-gray-200 dark:border-gray-700">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 dark:bg-gray-800/60">
              <tr className="text-left">
                {["Timestamp", "Agent", "Dept", "Action", "Policy", "Decision", "Severity", "Latency"].map((h) => (
                  <th key={h} className="px-4 py-3 font-medium text-gray-500 dark:text-gray-400 whitespace-nowrap">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
              {events.map((e: any) => (
                <tr key={e.event_id} className="hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors">
                  <td className="px-4 py-2.5 font-mono text-xs text-gray-500 dark:text-gray-400 whitespace-nowrap">
                    {new Date(e.timestamp).toLocaleString()}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-xs max-w-[140px] truncate">{e.agent_id}</td>
                  <td className="px-4 py-2.5 text-xs text-gray-500 dark:text-gray-400 capitalize">{e.department ?? "—"}</td>
                  <td className="px-4 py-2.5 text-xs">{e.action_type}</td>
                  <td className="px-4 py-2.5 text-xs text-gray-500 dark:text-gray-400 max-w-[160px] truncate">{e.policy_matched ?? "—"}</td>
                  <td className="px-4 py-2.5"><DecisionBadge decision={e.decision} /></td>
                  <td className="px-4 py-2.5"><SeverityBadge severity={e.severity} /></td>
                  <td className="px-4 py-2.5 text-xs text-right font-mono">{e.latency_ms}ms</td>
                </tr>
              ))}
              {events.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-sm text-gray-400 dark:text-gray-500">
                    No events found
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      <div className="flex items-center justify-between mt-4 text-sm text-gray-500 dark:text-gray-400">
        <span>{total.toLocaleString()} total events</span>
        <div className="flex items-center gap-2">
          <button
            className="px-3 py-1 border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
            disabled={page === 1}
            onClick={() => setPage((p) => p - 1)}
          >
            Prev
          </button>
          <span>Page {page}</span>
          <button
            className="px-3 py-1 border border-gray-300 dark:border-gray-600 rounded-lg disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
            disabled={events.length < 50}
            onClick={() => setPage((p) => p + 1)}
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
