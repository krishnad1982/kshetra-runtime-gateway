import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { fetchSRESummary, fetchAgentSLO, actCircuitBreaker } from "../api";

const CB_COLORS: Record<string, string> = {
  closed: "bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300",
  open: "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300",
  half_open: "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/40 dark:text-yellow-300",
};

function StatePill({ state }: { state: string }) {
  return (
    <span className={`text-xs px-2 py-0.5 rounded-full font-semibold capitalize ${CB_COLORS[state] ?? "bg-gray-100 text-gray-600"}`}>
      {state.replace("_", " ")}
    </span>
  );
}

function SLOBar({ metric, current, target }: { metric: string; current: number; target: number }) {
  const pct = target > 0 ? Math.min((current / target) * 100, 100) : 0;
  const ok = current <= target;
  return (
    <div className="space-y-0.5">
      <div className="flex justify-between text-xs text-gray-600 dark:text-gray-400">
        <span className="font-mono">{metric}</span>
        <span className={ok ? "text-green-600 dark:text-green-400" : "text-red-600 dark:text-red-400"}>
          {current.toFixed(4)} / {target.toFixed(4)}
        </span>
      </div>
      <div className="h-1.5 rounded-full bg-gray-200 dark:bg-gray-700">
        <div
          className={`h-1.5 rounded-full transition-all ${ok ? "bg-green-500" : "bg-red-500"}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

function AgentSLORow({ agentId }: { agentId: string }) {
  const { data } = useQuery({
    queryKey: ["agent-slo", agentId],
    queryFn: () => fetchAgentSLO(agentId),
  });
  const metrics: any[] = data?.metrics ?? [];
  if (metrics.length === 0) return null;
  return (
    <div className="bg-white dark:bg-gray-800 rounded-lg border border-gray-200 dark:border-gray-700 p-3 space-y-2">
      <p className="font-mono text-sm font-semibold">{agentId}</p>
      {metrics.map((m: any) => (
        <SLOBar key={m.metric} metric={m.metric} current={m.current} target={m.target} />
      ))}
    </div>
  );
}

export default function SREConsole() {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["sre-summary"],
    queryFn: fetchSRESummary,
  });

  const cbMut = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "trip" | "reset" }) =>
      actCircuitBreaker(id, action),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["sre-summary"] }),
  });

  const cbs: any[] = data?.circuit_breakers ?? [];
  const sloAgents: string[] = [...new Set<string>(cbs.map((cb: any) => cb.agent_id))];
  const unavailable = data?.status === "unavailable";

  const btnCls = "px-2.5 py-1 text-xs rounded-lg font-semibold transition-colors";

  return (
    <div className="p-6 space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">SRE Console</h1>
        {data && (
          <div className="flex gap-4 text-sm text-gray-600 dark:text-gray-400">
            <span>
              <span className="font-semibold text-red-600 dark:text-red-400">{data.cb_open ?? 0}</span> open
            </span>
            <span>
              <span className="font-semibold">{data.slo_count ?? 0}</span> SLOs defined
            </span>
          </div>
        )}
      </div>

      {unavailable && (
        <div className="text-sm text-yellow-700 bg-yellow-50 dark:bg-yellow-900/20 dark:text-yellow-300 border border-yellow-200 dark:border-yellow-800 rounded-lg px-4 py-3">
          Database unavailable — circuit breaker data unavailable.
        </div>
      )}

      {/* Circuit Breakers */}
      <section>
        <h2 className="text-sm font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-3">
          Circuit Breakers
        </h2>
        {isLoading ? (
          <p className="text-sm text-gray-400">Loading…</p>
        ) : cbs.length === 0 ? (
          <p className="text-sm text-gray-400">No circuit breakers configured.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-gray-500 dark:text-gray-400 border-b border-gray-200 dark:border-gray-700">
                  <th className="pb-2 pr-4 font-medium">Agent</th>
                  <th className="pb-2 pr-4 font-medium">State</th>
                  <th className="pb-2 pr-4 font-medium">Failures</th>
                  <th className="pb-2 pr-4 font-medium">Opened At</th>
                  <th className="pb-2 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100 dark:divide-gray-800">
                {cbs.map((cb: any) => (
                  <tr key={cb.agent_id}>
                    <td className="py-2 pr-4 font-mono">{cb.agent_id}</td>
                    <td className="py-2 pr-4">
                      <StatePill state={cb.state} />
                    </td>
                    <td className="py-2 pr-4 text-center">{cb.failure_count ?? 0}</td>
                    <td className="py-2 pr-4 text-gray-500 text-xs">
                      {cb.opened_at ? new Date(cb.opened_at).toLocaleString() : "—"}
                    </td>
                    <td className="py-2">
                      <div className="flex gap-1.5">
                        <button
                          onClick={() => cbMut.mutate({ id: cb.agent_id, action: "trip" })}
                          disabled={cbMut.isPending || cb.state === "open"}
                          className={`${btnCls} bg-red-100 hover:bg-red-200 text-red-700 dark:bg-red-900/30 dark:text-red-400 disabled:opacity-40`}
                        >
                          Trip
                        </button>
                        <button
                          onClick={() => cbMut.mutate({ id: cb.agent_id, action: "reset" })}
                          disabled={cbMut.isPending || cb.state === "closed"}
                          className={`${btnCls} bg-green-100 hover:bg-green-200 text-green-700 dark:bg-green-900/30 dark:text-green-400 disabled:opacity-40`}
                        >
                          Reset
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* SLO compliance */}
      {sloAgents.length > 0 && (
        <section>
          <h2 className="text-sm font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-wide mb-3">
            SLO Compliance
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
            {sloAgents.map((id) => (
              <AgentSLORow key={id} agentId={id} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
