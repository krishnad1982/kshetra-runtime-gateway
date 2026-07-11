import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { fetchAgents, fetchDepartments } from "../api";

function computeScore(agent: any): number {
  const total = agent.action_count ?? 0;
  const violations = agent.violation_count ?? 0;
  const avgLatency = agent.avg_latency_ms ?? 0;
  const lastSeen = agent.last_seen ? new Date(agent.last_seen).getTime() : 0;
  const daysSince = lastSeen ? (Date.now() - lastSeen) / 86_400_000 : 30;

  let score = 100;
  score -= Math.min(total > 0 ? (violations / total) * 40 : 0, 40);
  score -= Math.min(avgLatency / 100, 30);
  score -= Math.min((daysSince / 7) * 30, 30);
  return Math.max(0, Math.min(100, Math.round(score)));
}

function ScorePill({ score }: { score: number }) {
  const cls =
    score >= 80
      ? "bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300"
      : score >= 60
      ? "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/40 dark:text-yellow-300"
      : "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300";
  return (
    <span className={`shrink-0 text-xs px-2 py-0.5 rounded-full font-mono font-semibold ${cls}`}>
      {score}
    </span>
  );
}

export default function AgentHealth() {
  const navigate = useNavigate();
  const [department, setDepartment] = useState("");

  const { data: deptData } = useQuery({ queryKey: ["departments"], queryFn: fetchDepartments });
  const departments: any[] = deptData?.departments ?? [];

  const { data, isLoading } = useQuery({
    queryKey: ["agents", department],
    queryFn: () => fetchAgents({ department: department || undefined }),
  });
  const agents: any[] = (data as any)?.agents ?? [];

  const selectCls =
    "px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500";

  return (
    <div className="p-6">
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Agent Health</h1>
        <select
          value={department}
          onChange={(e) => setDepartment(e.target.value)}
          className={selectCls}
        >
          <option value="">All departments</option>
          {departments.map((d: any) => (
            <option key={d.id} value={d.id}>{d.name}</option>
          ))}
        </select>
      </div>

      {isLoading ? (
        <p className="text-gray-500 dark:text-gray-400">Loading…</p>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {agents.map((agent: any) => {
            const score = computeScore(agent);
            const types: string[] = Array.isArray(agent.agent_types) ? agent.agent_types : [];
            const depts: string[] = Array.isArray(agent.departments)
              ? agent.departments.filter(Boolean)
              : [];
            return (
              <div
                key={agent.agent_id}
                onClick={() => navigate(`/agents/${encodeURIComponent(agent.agent_id)}`)}
                className="cursor-pointer border border-gray-200 dark:border-gray-700 rounded-xl p-4 shadow-sm bg-white dark:bg-gray-800 hover:border-blue-300 dark:hover:border-blue-600 hover:shadow-md transition-all"
              >
                <div className="flex justify-between items-start gap-2">
                  <div className="min-w-0">
                    <p className="font-semibold font-mono text-sm truncate">{agent.agent_id}</p>
                    <div className="flex flex-wrap gap-1 mt-1.5">
                      {types.map((t: string) => (
                        <span
                          key={t}
                          className="text-xs px-1.5 py-0.5 rounded bg-gray-100 dark:bg-gray-700 text-gray-600 dark:text-gray-300"
                        >
                          {t}
                        </span>
                      ))}
                      {depts.map((d: string) => (
                        <span
                          key={d}
                          className="text-xs px-1.5 py-0.5 rounded bg-blue-50 dark:bg-blue-900/30 text-blue-600 dark:text-blue-300 capitalize"
                        >
                          {d}
                        </span>
                      ))}
                    </div>
                  </div>
                  <ScorePill score={score} />
                </div>

                <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
                  <div>
                    <p className="text-gray-500 dark:text-gray-400">Events</p>
                    <p className="font-mono font-medium mt-0.5">
                      {(agent.action_count ?? 0).toLocaleString()}
                    </p>
                  </div>
                  <div>
                    <p className="text-gray-500 dark:text-gray-400">Violations</p>
                    <p className={`font-mono font-medium mt-0.5 ${(agent.violation_count ?? 0) > 0 ? "text-red-500" : ""}`}>
                      {(agent.violation_count ?? 0).toLocaleString()}
                    </p>
                  </div>
                  <div>
                    <p className="text-gray-500 dark:text-gray-400">Avg Latency</p>
                    <p className="font-mono font-medium mt-0.5">
                      {agent.avg_latency_ms != null ? `${Number(agent.avg_latency_ms).toFixed(2)}ms` : "—"}
                    </p>
                  </div>
                </div>

                {agent.last_seen && (
                  <p className="mt-2.5 text-xs text-gray-400 dark:text-gray-500">
                    Last seen {new Date(agent.last_seen).toLocaleString()}
                  </p>
                )}
              </div>
            );
          })}
          {agents.length === 0 && (
            <p className="text-sm text-gray-500 dark:text-gray-400 col-span-full">
              {department ? `No agents in "${department}".` : "No agents connected."}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
