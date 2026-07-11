import { useQuery } from "@tanstack/react-query";
import { useParams, useNavigate, Link } from "react-router-dom";
import { fetchDepartment, fetchMetricsSummary, fetchMetricsTrend } from "../api";
import StatCard from "../components/StatCard";
import TrendChart from "../components/TrendChart";

export default function DeptOverview() {
  const { deptId } = useParams<{ deptId: string }>();
  const navigate = useNavigate();

  const { data: dept, isLoading } = useQuery({
    queryKey: ["department", deptId],
    queryFn: () => fetchDepartment(deptId!),
    enabled: !!deptId,
  });

  const { data: summary } = useQuery({
    queryKey: ["metrics-summary", deptId],
    queryFn: () => fetchMetricsSummary(deptId),
    enabled: !!deptId,
  });

  const { data: trend } = useQuery({
    queryKey: ["metrics-trend", deptId],
    queryFn: () => fetchMetricsTrend(7, deptId),
    enabled: !!deptId,
  });

  const agents: any[] = dept?.agents ?? [];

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
      <div className="flex items-center gap-2 mb-1 text-sm text-gray-500 dark:text-gray-400">
        <Link to="/" className="hover:text-gray-800 dark:hover:text-gray-200">Overview</Link>
        <span>/</span>
        <span className="text-gray-900 dark:text-white font-medium">{deptId}</span>
      </div>

      <h1 className="text-2xl font-bold mb-6 capitalize">{deptId}</h1>

      {isLoading ? (
        <p className="text-gray-500 dark:text-gray-400">Loading…</p>
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4 mb-8">
            {cards.map((c) => (
              <StatCard key={c.label} label={c.label} value={c.value} />
            ))}
          </div>

          <div className="mb-8 rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 p-5 shadow-sm">
            <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300 mb-3">7-Day Trend</h2>
            <TrendChart data={trend?.trend ?? []} />
          </div>

          {/* Agent table */}
          <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-sm overflow-hidden">
            <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-700">
              <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">Agents</h2>
            </div>
            {agents.length === 0 ? (
              <p className="px-5 py-4 text-sm text-gray-400 dark:text-gray-500">No agents in this department yet.</p>
            ) : (
              <table className="w-full text-sm">
                <thead className="bg-gray-50 dark:bg-gray-700/50">
                  <tr>
                    <th className="text-left px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Agent ID</th>
                    <th className="text-right px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Events</th>
                    <th className="text-right px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Violations</th>
                    <th className="text-right px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Avg Latency</th>
                    <th className="text-right px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Last seen</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
                  {agents.map((a: any) => (
                    <tr
                      key={a.agent_id}
                      onClick={() => navigate(`/agents/${encodeURIComponent(a.agent_id)}`)}
                      className="cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-700/40 transition-colors"
                    >
                      <td className="px-5 py-3 font-mono text-xs">{a.agent_id}</td>
                      <td className="px-5 py-3 text-right font-mono text-gray-600 dark:text-gray-300">{(a.action_count ?? 0).toLocaleString()}</td>
                      <td className="px-5 py-3 text-right font-mono text-gray-600 dark:text-gray-300">{a.violation_count ?? 0}</td>
                      <td className="px-5 py-3 text-right font-mono text-gray-600 dark:text-gray-300">
                        {a.avg_latency_ms != null ? `${Number(a.avg_latency_ms).toFixed(2)}ms` : "—"}
                      </td>
                      <td className="px-5 py-3 text-right text-xs text-gray-400 dark:text-gray-500">
                        {a.last_seen ? new Date(a.last_seen).toLocaleString() : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </div>
  );
}
