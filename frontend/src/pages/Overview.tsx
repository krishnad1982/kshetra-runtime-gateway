import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { fetchMetricsSummary, fetchMetricsTrend, fetchDepartments } from "../api";
import StatCard from "../components/StatCard";
import TrendChart from "../components/TrendChart";
import DecisionBadge from "../components/DecisionBadge";
import { useWebSocket } from "../hooks/useWebSocket";

function DenyRateBadge({ deny, total }: { deny: number; total: number }) {
  const rate = total > 0 ? deny / total : 0;
  const pct = (rate * 100).toFixed(1);
  const warn = rate > 0.1;
  return (
    <span className={`text-xs font-mono px-1.5 py-0.5 rounded ${warn ? "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300" : "bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300"}`}>
      {pct}% {warn ? "⚠" : "✓"}
    </span>
  );
}

export default function Overview() {
  const navigate = useNavigate();
  const { data: summary } = useQuery({ queryKey: ["metrics-summary"], queryFn: () => fetchMetricsSummary() });
  const { data: trend } = useQuery({ queryKey: ["metrics-trend"], queryFn: () => fetchMetricsTrend(7) });
  const { data: deptData } = useQuery({ queryKey: ["departments"], queryFn: fetchDepartments });
  const { connected, recentEvents } = useWebSocket();

  const departments: any[] = deptData?.departments ?? [];

  const cards = [
    { label: "Total Events", value: summary?.total_events ?? 0 },
    { label: "Allowed", value: summary?.allow ?? 0 },
    { label: "Denied", value: summary?.deny ?? 0 },
    { label: "Redacted", value: summary?.redact ?? 0 },
    { label: "Violations Today", value: summary?.violations_today ?? 0 },
    { label: "Active Agents", value: summary?.active_agents ?? 0 },
  ];

  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold mb-6">Overview</h1>

      {/* Org-level summary cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 gap-4 mb-8">
        {cards.map((c) => (
          <StatCard key={c.label} label={c.label} value={c.value} />
        ))}
      </div>

      {/* Department comparison table */}
      {departments.length > 0 && (
        <div className="mb-8 rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-sm overflow-hidden">
          <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-700">
            <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">Departments</h2>
          </div>
          <table className="w-full text-sm">
            <thead className="bg-gray-50 dark:bg-gray-700/50">
              <tr>
                <th className="text-left px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Department</th>
                <th className="text-right px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Agents</th>
                <th className="text-right px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Events</th>
                <th className="text-right px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Deny rate</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
              {departments.map((d: any) => (
                <tr
                  key={d.id}
                  onClick={() => navigate(`/dept/${d.id}`)}
                  className="cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-700/40 transition-colors"
                >
                  <td className="px-5 py-3 font-medium">{d.name}</td>
                  <td className="px-5 py-3 text-right font-mono text-gray-600 dark:text-gray-300">{d.agent_count ?? 0}</td>
                  <td className="px-5 py-3 text-right font-mono text-gray-600 dark:text-gray-300">{(d.event_count ?? 0).toLocaleString()}</td>
                  <td className="px-5 py-3 text-right">
                    <DenyRateBadge deny={d.violation_count ?? 0} total={d.event_count ?? 0} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Trend + live feed */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300 mb-3">7-Day Trend</h2>
          <TrendChart data={trend?.trend ?? []} />
        </div>

        <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 shadow-sm">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">Live Events</h2>
            <span className={`inline-flex items-center gap-1.5 text-xs ${connected ? "text-green-500" : "text-gray-400"}`}>
              <span className={`w-1.5 h-1.5 rounded-full ${connected ? "bg-green-500" : "bg-gray-400"}`} />
              {connected ? "Live" : "Connecting…"}
            </span>
          </div>
          {recentEvents.length === 0 ? (
            <p className="text-sm text-gray-400 dark:text-gray-500">No events yet</p>
          ) : (
            <ul className="space-y-2.5">
              {recentEvents.slice(0, 5).map((e) => (
                <li key={e.event_id} className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="font-mono text-xs truncate text-gray-700 dark:text-gray-300">{e.agent_id}</p>
                    <p className="text-xs text-gray-400 dark:text-gray-500">{e.action_type}</p>
                  </div>
                  <DecisionBadge decision={e.decision} />
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
