import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  fetchTrustMap,
  fetchImpersonationAlerts,
  registerAgentIdentity,
} from "../api";

function RingChip({ ring }: { ring: number }) {
  const labels: Record<number, string> = {
    0: "trusted",
    1: "standard",
    2: "restricted",
    3: "sandboxed",
    98: "suspended",
    99: "killed",
  };
  const colors: Record<number, string> = {
    0: "bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300",
    1: "bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300",
    2: "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/40 dark:text-yellow-300",
    3: "bg-gray-100 text-gray-700 dark:bg-gray-700 dark:text-gray-300",
    98: "bg-orange-100 text-orange-700 dark:bg-orange-900/40 dark:text-orange-300",
    99: "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300",
  };
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full font-semibold ${colors[ring] ?? colors[3]}`}>
      R{ring} {labels[ring] ?? "unknown"}
    </span>
  );
}

function TrustBadge({ score }: { score: number }) {
  const cls =
    score >= 0.8
      ? "bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300"
      : score >= 0.5
      ? "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/40 dark:text-yellow-300"
      : "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300";
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full font-mono font-semibold ${cls}`}>
      {score.toFixed(2)}
    </span>
  );
}

export default function TrustMap() {
  const qc = useQueryClient();
  const [days, setDays] = useState(30);
  const [registerTarget, setRegisterTarget] = useState<string | null>(null);

  const { data: mapData, isLoading } = useQuery({
    queryKey: ["trust-map", days],
    queryFn: () => fetchTrustMap(days),
  });
  const { data: alertData } = useQuery({
    queryKey: ["impersonation-alerts"],
    queryFn: () => fetchImpersonationAlerts(),
  });

  const nodes: any[] = mapData?.nodes ?? [];
  const edges: any[] = mapData?.edges ?? [];
  const alerts: any[] = alertData?.alerts ?? [];
  const unavailable = mapData?.status === "unavailable";

  const registerMut = useMutation({
    mutationFn: (id: string) => registerAgentIdentity(id, { ring_level: 3 }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["trust-map"] });
      setRegisterTarget(null);
    },
  });

  const selectCls =
    "px-3 py-1.5 text-sm border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500";

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Trust Map</h1>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className={selectCls}>
          <option value={7}>Last 7 days</option>
          <option value={30}>Last 30 days</option>
          <option value={90}>Last 90 days</option>
        </select>
      </div>

      {unavailable && (
        <div className="text-sm text-yellow-700 bg-yellow-50 dark:bg-yellow-900/20 dark:text-yellow-300 border border-yellow-200 dark:border-yellow-800 rounded-lg px-4 py-3">
          Database unavailable — showing cached or empty data.
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Agent nodes */}
        <div className="lg:col-span-1 space-y-3">
          <h2 className="text-sm font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wide">
            Agents ({mapData?.total_agents ?? 0})
          </h2>
          {isLoading ? (
            <p className="text-sm text-gray-400">Loading…</p>
          ) : nodes.length === 0 ? (
            <p className="text-sm text-gray-400">No registered agents.</p>
          ) : (
            nodes.map((n: any) => (
              <div
                key={n.id}
                className="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-3 space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-sm font-medium truncate">{n.id}</span>
                  <TrustBadge score={n.trust_score ?? 1} />
                </div>
                <div className="flex items-center gap-2">
                  <RingChip ring={n.ring_level ?? 3} />
                  {n.did && (
                    <span className="text-xs text-gray-400 font-mono truncate">{n.did}</span>
                  )}
                </div>
                {!n.did && (
                  <button
                    onClick={() => registerMut.mutate(n.id)}
                    disabled={registerMut.isPending && registerTarget === n.id}
                    className="text-xs text-blue-600 dark:text-blue-400 hover:underline"
                    onMouseEnter={() => setRegisterTarget(n.id)}
                  >
                    Register identity
                  </button>
                )}
              </div>
            ))
          )}
        </div>

        {/* A2A edges */}
        <div className="lg:col-span-1">
          <h2 className="text-sm font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-3">
            A2A Calls
          </h2>
          {edges.length === 0 ? (
            <p className="text-sm text-gray-400">No agent-to-agent calls in period.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-gray-500 dark:text-gray-400 border-b border-gray-200 dark:border-gray-700">
                    <th className="pb-2 pr-3 font-medium">Caller</th>
                    <th className="pb-2 pr-3 font-medium">Callee</th>
                    <th className="pb-2 font-medium text-right">Calls</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100 dark:divide-gray-800">
                  {edges.map((e: any, i: number) => (
                    <tr key={i}>
                      <td className="py-1.5 pr-3 font-mono truncate max-w-[8rem]">{e.caller}</td>
                      <td className="py-1.5 pr-3 font-mono truncate max-w-[8rem]">{e.callee}</td>
                      <td className="py-1.5 text-right font-semibold">{e.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Impersonation alerts */}
        <div className="lg:col-span-1 space-y-3">
          <h2 className="text-sm font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wide">
            Impersonation Alerts ({alerts.length})
          </h2>
          {alerts.length === 0 ? (
            <p className="text-sm text-gray-400">No active alerts.</p>
          ) : (
            alerts.map((a: any) => (
              <div
                key={a.id}
                className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 rounded-lg p-3 space-y-1"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono text-sm font-medium">{a.agent_id}</span>
                  <span className="text-xs text-red-600 dark:text-red-400 font-semibold">
                    {(a.confidence * 100).toFixed(0)}% confidence
                  </span>
                </div>
                <p className="text-xs text-gray-600 dark:text-gray-400">
                  Suspected caller: <span className="font-mono">{a.suspected_caller}</span>
                </p>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
