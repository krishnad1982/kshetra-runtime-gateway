import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { fetchAgents, fetchAgentRing, assignRing, triggerKillSwitch, fetchKillHistory } from "../api";

const RING_LABELS: Record<number, string> = {
  0: "Trusted / Kernel",
  1: "Standard",
  2: "Restricted",
  3: "Sandboxed",
  98: "Suspended",
  99: "Killed",
};

const RING_COLORS: Record<number, string> = {
  0: "border-purple-400 bg-purple-50 dark:bg-purple-900/20",
  1: "border-blue-400 bg-blue-50 dark:bg-blue-900/20",
  2: "border-yellow-400 bg-yellow-50 dark:bg-yellow-900/20",
  3: "border-gray-300 bg-gray-50 dark:bg-gray-800",
  98: "border-orange-400 bg-orange-50 dark:bg-orange-900/20",
  99: "border-red-500 bg-red-50 dark:bg-red-900/20",
};

function StateBadge({ ring }: { ring: number }) {
  if (ring === 99)
    return <span className="text-xs font-bold text-red-600 dark:text-red-400 uppercase">KILLED</span>;
  if (ring === 98)
    return <span className="text-xs font-bold text-orange-600 dark:text-orange-400 uppercase">SUSPENDED</span>;
  return null;
}

function AgentPanel({ agentId, onClose }: { agentId: string; onClose: () => void }) {
  const qc = useQueryClient();
  const { data: ringData } = useQuery({
    queryKey: ["agent-ring", agentId],
    queryFn: () => fetchAgentRing(agentId),
  });
  const { data: histData } = useQuery({
    queryKey: ["kill-history", agentId],
    queryFn: () => fetchKillHistory(agentId),
  });

  const ringMut = useMutation({
    mutationFn: (level: number) => assignRing(agentId, level),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["agent-ring", agentId] }),
  });
  const killMut = useMutation({
    mutationFn: ({ action, reason }: { action: string; reason?: string }) =>
      triggerKillSwitch(agentId, action, reason),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["agent-ring", agentId] });
      qc.invalidateQueries({ queryKey: ["kill-history", agentId] });
      qc.invalidateQueries({ queryKey: ["agents"] });
    },
  });

  const ring = ringData?.ring_level ?? 3;
  const events: any[] = histData?.events ?? [];

  const btnCls = "px-3 py-1 text-xs rounded-lg font-semibold transition-colors";

  return (
    <div className="fixed inset-y-0 right-0 w-80 bg-white dark:bg-gray-900 border-l border-gray-200 dark:border-gray-700 shadow-xl z-50 flex flex-col">
      <div className="flex items-center justify-between px-4 py-3 border-b border-gray-200 dark:border-gray-700">
        <h3 className="font-semibold font-mono">{agentId}</h3>
        <button onClick={onClose} className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-200 text-lg">×</button>
      </div>
      <div className="flex-1 overflow-y-auto p-4 space-y-5">
        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-1">Current Ring</p>
          <p className="font-semibold">
            R{ring} — {RING_LABELS[ring] ?? "unknown"}
          </p>
          <StateBadge ring={ring} />
        </div>

        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-2">Assign Ring</p>
          <div className="flex flex-wrap gap-2">
            {[0, 1, 2, 3].map((lvl) => (
              <button
                key={lvl}
                onClick={() => ringMut.mutate(lvl)}
                disabled={ringMut.isPending || lvl === ring}
                className={`${btnCls} ${lvl === ring ? "bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300" : "bg-gray-100 hover:bg-gray-200 dark:bg-gray-700 dark:hover:bg-gray-600 text-gray-700 dark:text-gray-300"}`}
              >
                R{lvl}
              </button>
            ))}
          </div>
        </div>

        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-2">Kill Switch</p>
          <div className="flex gap-2">
            <button
              onClick={() => killMut.mutate({ action: "kill", reason: "Manual" })}
              disabled={killMut.isPending}
              className={`${btnCls} bg-red-100 hover:bg-red-200 text-red-700 dark:bg-red-900/30 dark:hover:bg-red-900/50 dark:text-red-400`}
            >
              Kill
            </button>
            <button
              onClick={() => killMut.mutate({ action: "suspend" })}
              disabled={killMut.isPending}
              className={`${btnCls} bg-orange-100 hover:bg-orange-200 text-orange-700 dark:bg-orange-900/30 dark:text-orange-400`}
            >
              Suspend
            </button>
            <button
              onClick={() => killMut.mutate({ action: "restore" })}
              disabled={killMut.isPending}
              className={`${btnCls} bg-green-100 hover:bg-green-200 text-green-700 dark:bg-green-900/30 dark:text-green-400`}
            >
              Restore
            </button>
          </div>
        </div>

        <div>
          <p className="text-xs text-gray-500 uppercase tracking-wide mb-2">Kill History</p>
          {events.length === 0 ? (
            <p className="text-xs text-gray-400">No events.</p>
          ) : (
            <ul className="space-y-1.5">
              {events.map((ev: any) => (
                <li key={ev.id} className="text-xs text-gray-700 dark:text-gray-300 border-l-2 border-gray-300 dark:border-gray-600 pl-2">
                  <span className="font-semibold uppercase">{ev.action}</span>{" "}
                  {ev.reason && <span className="text-gray-500">— {ev.reason}</span>}
                  <br />
                  <span className="text-gray-400">{new Date(ev.created_at).toLocaleString()}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

export default function RuntimeRings() {
  const [selected, setSelected] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["agents"],
    queryFn: () => fetchAgents({ page_size: 200 }),
  });
  const agents: any[] = (data as any)?.agents ?? [];

  const byRing: Record<number, any[]> = { 0: [], 1: [], 2: [], 3: [], 98: [], 99: [] };
  agents.forEach((a) => {
    const ring = a.ring_level ?? 3;
    const bucket = ring >= 98 ? ring : Math.min(Math.max(ring, 0), 3);
    if (byRing[bucket]) byRing[bucket].push(a);
    else byRing[3].push(a);
  });

  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold mb-6">Runtime Rings</h1>

      {isLoading ? (
        <p className="text-sm text-gray-400">Loading…</p>
      ) : (
        <div className="space-y-4">
          {[0, 1, 2, 3, 98, 99].map((ring) => (
            <div
              key={ring}
              className={`rounded-xl border-2 p-4 ${RING_COLORS[ring]}`}
            >
              <div className="flex items-center gap-3 mb-3">
                <span className="text-sm font-bold">Ring {ring}</span>
                <span className="text-sm text-gray-600 dark:text-gray-400">{RING_LABELS[ring]}</span>
                <span className="ml-auto text-xs text-gray-500">{byRing[ring]?.length ?? 0} agents</span>
              </div>
              {(byRing[ring]?.length ?? 0) === 0 ? (
                <p className="text-xs text-gray-400 italic">No agents</p>
              ) : (
                <div className="flex flex-wrap gap-2">
                  {byRing[ring].map((a: any) => (
                    <button
                      key={a.agent_id}
                      onClick={() => setSelected(a.agent_id)}
                      className="px-3 py-1 text-xs rounded-lg bg-white/70 dark:bg-gray-800/70 border border-gray-300 dark:border-gray-600 font-mono hover:border-blue-400 transition-colors"
                    >
                      {a.agent_id}
                      {ring === 99 && <span className="ml-1 text-red-500 font-bold">KILLED</span>}
                      {ring === 98 && <span className="ml-1 text-orange-500 font-bold">SUSP</span>}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {selected && <AgentPanel agentId={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}
