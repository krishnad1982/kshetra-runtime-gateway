import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import yaml from "js-yaml";
import { fetchPolicies, createPolicy, deletePolicy } from "../api";

export default function PolicyManager() {
  const [policyId, setPolicyId] = useState("");
  const [draft, setDraft] = useState("");
  const [parseError, setParseError] = useState<string | null>(null);
  const qc = useQueryClient();

  const { data } = useQuery({ queryKey: ["policies"], queryFn: fetchPolicies });

  const saveMutation = useMutation({
    mutationFn: createPolicy,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["policies"] });
      setPolicyId("");
      setDraft("");
      setParseError(null);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deletePolicy,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["policies"] }),
  });

  function handleSave() {
    if (!policyId.trim()) {
      setParseError("Policy ID is required.");
      return;
    }
    let parsed: unknown;
    try {
      parsed = yaml.load(draft);
    } catch (err: any) {
      setParseError(`YAML parse error: ${err.message}`);
      return;
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      setParseError("YAML must be a mapping (object), not a scalar or list.");
      return;
    }
    setParseError(null);
    saveMutation.mutate({ id: policyId.trim(), content: parsed as object });
  }

  function handleDelete(id: string) {
    if (window.confirm(`Delete policy "${id}"?`)) {
      deleteMutation.mutate(id);
    }
  }

  const policies: any[] = data?.policies ?? [];

  const inputCls =
    "w-full px-3 py-2 text-sm border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500";

  return (
    <div className="p-6">
      <h1 className="text-2xl font-bold mb-6">Policy Manager</h1>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div>
          <h2 className="font-semibold mb-3 text-gray-700 dark:text-gray-300">
            Active Policies ({policies.length})
          </h2>
          {policies.length === 0 ? (
            <p className="text-sm text-gray-400 dark:text-gray-500">No policies loaded.</p>
          ) : (
            <ul className="space-y-2">
              {policies.map((p: any) => {
                const id = p.file_id ?? p.id ?? p.name;
                const name = p.policies?.[0]?.name ?? p.name ?? id;
                const sev = p.policies?.[0]?.severity ?? p.severity;
                return (
                  <li
                    key={id}
                    className="border border-gray-200 dark:border-gray-700 rounded-lg p-3 flex justify-between items-center bg-white dark:bg-gray-800"
                  >
                    <div>
                      <p className="font-mono text-sm text-gray-800 dark:text-gray-200">{name}</p>
                      {sev && (
                        <p className="text-xs text-gray-400 dark:text-gray-500 mt-0.5">{sev}</p>
                      )}
                    </div>
                    <button
                      onClick={() => handleDelete(id)}
                      disabled={deleteMutation.isPending}
                      className="text-xs text-red-500 hover:text-red-700 disabled:opacity-40 transition-colors"
                    >
                      Delete
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div>
          <h2 className="font-semibold mb-3 text-gray-700 dark:text-gray-300">New Policy (YAML)</h2>
          <input
            type="text"
            placeholder="Policy ID (e.g. deny-pii)"
            value={policyId}
            onChange={(e) => setPolicyId(e.target.value)}
            className={`${inputCls} mb-2`}
          />
          <textarea
            className={`${inputCls} h-56 font-mono resize-none`}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={"policies:\n  - name: my-policy\n    trigger: tool_call\n    action: deny"}
          />
          {(parseError || saveMutation.isError) && (
            <p className="text-xs text-red-500 mt-1.5">
              {parseError ?? "Save failed — check the API response."}
            </p>
          )}
          <button
            className="mt-2 px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white text-sm rounded-lg disabled:opacity-50 transition-colors"
            disabled={saveMutation.isPending || !draft.trim()}
            onClick={handleSave}
          >
            {saveMutation.isPending ? "Saving…" : "Save Policy"}
          </button>
        </div>
      </div>
    </div>
  );
}
