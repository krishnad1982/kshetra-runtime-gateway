import { useQuery } from "@tanstack/react-query";
import { useParams, Link } from "react-router-dom";
import { fetchAgentStats, fetchEvents } from "../api";
import StatCard from "../components/StatCard";
import DecisionBadge from "../components/DecisionBadge";
import SeverityBadge from "../components/SeverityBadge";

const OTEL_TEMPLATE = import.meta.env.VITE_OTEL_DEEP_LINK_TEMPLATE ?? "";
const REPO_TEMPLATE = import.meta.env.VITE_REPO_LINK_TEMPLATE ?? "";

function otelLink(traceId: string): string | null {
  if (!OTEL_TEMPLATE) return null;
  return OTEL_TEMPLATE.replace("{trace_id}", traceId);
}

function repoLink(policyName: string): string | null {
  if (!REPO_TEMPLATE) return null;
  return REPO_TEMPLATE.replace("{policy_name}", encodeURIComponent(policyName));
}

export default function AgentDetail() {
  const { agentId } = useParams<{ agentId: string }>();
  const decoded = decodeURIComponent(agentId ?? "");

  const { data: stats, isLoading: statsLoading } = useQuery({
    queryKey: ["agent-stats", decoded],
    queryFn: () => fetchAgentStats(decoded),
    enabled: !!decoded,
  });

  const { data: eventsData, isLoading: eventsLoading } = useQuery({
    queryKey: ["agent-events", decoded],
    queryFn: () => fetchEvents({ page: 1, page_size: 50, agent_id: decoded }),
    enabled: !!decoded,
  });

  const events: any[] = eventsData?.events ?? [];
  const dept = stats?.departments?.[0] ?? null;

  return (
    <div className="p-6">
      {/* Breadcrumb */}
      <div className="flex items-center gap-2 mb-1 text-sm text-gray-500 dark:text-gray-400">
        <Link to="/" className="hover:text-gray-800 dark:hover:text-gray-200">Overview</Link>
        {dept && (
          <>
            <span>/</span>
            <Link to={`/dept/${dept}`} className="hover:text-gray-800 dark:hover:text-gray-200 capitalize">{dept}</Link>
          </>
        )}
        <span>/</span>
        <span className="text-gray-900 dark:text-white font-mono text-xs">{decoded}</span>
      </div>

      <h1 className="text-2xl font-bold mb-6 font-mono">{decoded}</h1>

      {statsLoading ? (
        <p className="text-gray-500 dark:text-gray-400">Loading…</p>
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
            <StatCard label="Total Events" value={stats?.total_actions ?? 0} />
            <StatCard label="Allowed" value={stats?.allowed ?? 0} />
            <StatCard label="Violations" value={stats?.violations ?? 0} />
            <StatCard label="Avg Latency" value={stats?.avg_latency_ms != null ? `${Number(stats.avg_latency_ms).toFixed(2)}ms` : "—"} />
          </div>

          {/* Event history */}
          <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-sm overflow-hidden">
            <div className="px-5 py-3 border-b border-gray-200 dark:border-gray-700 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-gray-600 dark:text-gray-300">Recent Events</h2>
              <span className="text-xs text-gray-400 dark:text-gray-500">last 50</span>
            </div>

            {eventsLoading ? (
              <p className="px-5 py-4 text-sm text-gray-400">Loading…</p>
            ) : events.length === 0 ? (
              <p className="px-5 py-4 text-sm text-gray-400 dark:text-gray-500">No events found.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-gray-50 dark:bg-gray-700/50">
                    <tr>
                      <th className="text-left px-4 py-2.5 font-medium text-gray-500 dark:text-gray-400">Time</th>
                      <th className="text-left px-4 py-2.5 font-medium text-gray-500 dark:text-gray-400">Action</th>
                      <th className="text-left px-4 py-2.5 font-medium text-gray-500 dark:text-gray-400">Policy</th>
                      <th className="text-left px-4 py-2.5 font-medium text-gray-500 dark:text-gray-400">Decision</th>
                      <th className="text-left px-4 py-2.5 font-medium text-gray-500 dark:text-gray-400">Severity</th>
                      <th className="text-right px-4 py-2.5 font-medium text-gray-500 dark:text-gray-400">Links</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
                    {events.map((e: any) => {
                      const otl = otelLink(e.event_id);
                      const repo = e.policy_matched && e.policy_matched !== "none"
                        ? repoLink(e.policy_matched)
                        : null;
                      return (
                        <tr key={e.event_id} className="hover:bg-gray-50 dark:hover:bg-gray-700/30">
                          <td className="px-4 py-2.5 font-mono text-gray-500 dark:text-gray-400 whitespace-nowrap">
                            {new Date(e.timestamp).toLocaleTimeString()}
                          </td>
                          <td className="px-4 py-2.5 font-mono">{e.action_type}</td>
                          <td className="px-4 py-2.5 text-gray-600 dark:text-gray-300">
                            {e.policy_matched && e.policy_matched !== "none" ? e.policy_matched : <span className="text-gray-300 dark:text-gray-600">—</span>}
                          </td>
                          <td className="px-4 py-2.5"><DecisionBadge decision={e.decision} /></td>
                          <td className="px-4 py-2.5"><SeverityBadge severity={e.severity} /></td>
                          <td className="px-4 py-2.5 text-right">
                            <span className="inline-flex gap-2">
                              {otl && (
                                <a href={otl} target="_blank" rel="noreferrer"
                                   className="text-blue-500 hover:underline" title="Open in OTel tool">trace</a>
                              )}
                              {repo && (
                                <a href={repo} target="_blank" rel="noreferrer"
                                   className="text-blue-500 hover:underline" title="Edit policy in repo">policy</a>
                              )}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
