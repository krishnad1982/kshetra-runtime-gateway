import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { fetchApprovals, approveRequest, denyRequest, fetchDepartments } from "../api";

const PAGE_SIZE = 50;

const STATUS_OPTIONS = [
  { value: "", label: "All statuses" },
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "denied", label: "Denied" },
];

function StatusBadge({ status }: { status: string }) {
  const cls =
    status === "approved"
      ? "bg-green-100 text-green-700 dark:bg-green-900/40 dark:text-green-300"
      : status === "denied"
      ? "bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300"
      : status === "pending"
      ? "bg-yellow-100 text-yellow-800 dark:bg-yellow-900/40 dark:text-yellow-300"
      : "bg-gray-100 text-gray-500 dark:bg-gray-700 dark:text-gray-400";
  return (
    <span className={`text-xs px-1.5 py-0.5 rounded font-medium capitalize ${cls}`}>
      {status}
    </span>
  );
}

const selectCls =
  "text-sm border border-gray-300 dark:border-gray-600 rounded-lg px-3 py-1.5 bg-white dark:bg-gray-800 text-gray-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500";

const btnCls = (variant: "approve" | "deny") =>
  variant === "approve"
    ? "text-xs px-2.5 py-1 rounded-lg font-medium bg-green-100 text-green-700 hover:bg-green-200 dark:bg-green-900/40 dark:text-green-300 dark:hover:bg-green-900/60 transition-colors"
    : "text-xs px-2.5 py-1 rounded-lg font-medium bg-red-100 text-red-700 hover:bg-red-200 dark:bg-red-900/40 dark:text-red-300 dark:hover:bg-red-900/60 transition-colors";

export default function Approvals() {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("pending");
  const [department, setDepartment] = useState("");

  const queryClient = useQueryClient();

  const { data: deptData } = useQuery({ queryKey: ["departments"], queryFn: fetchDepartments });
  const departments: any[] = deptData?.departments ?? [];

  const filters = {
    page,
    page_size: PAGE_SIZE,
    ...(status && { status }),
    ...(department && { department }),
  };

  const { data, isLoading } = useQuery({
    queryKey: ["approvals", filters],
    queryFn: () => fetchApprovals(filters),
  });

  const approvals: any[] = data?.approvals ?? [];
  const total: number = data?.total ?? 0;
  const totalPages = Math.ceil(total / PAGE_SIZE);

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["approvals"] });

  const approveMutation = useMutation({
    mutationFn: ({ id, comment }: { id: string; comment?: string }) =>
      approveRequest(id, comment),
    onSuccess: invalidate,
  });

  const denyMutation = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason?: string }) =>
      denyRequest(id, reason),
    onSuccess: invalidate,
  });

  function handleApprove(id: string) {
    const comment = window.prompt("Optional comment (leave blank to skip):");
    approveMutation.mutate({ id, comment: comment ?? undefined });
  }

  function handleDeny(id: string) {
    const reason = window.prompt("Reason for denial (leave blank to skip):");
    denyMutation.mutate({ id, reason: reason ?? undefined });
  }

  function resetPage() {
    setPage(1);
  }

  return (
    <div className="p-6">
      {/* Header */}
      <div className="flex items-start justify-between mb-6">
        <div>
          <h1 className="text-2xl font-bold">Approvals</h1>
          <p className="text-sm text-gray-500 dark:text-gray-400 mt-1">
            Human-in-the-loop review queue for agents that require approval before acting.
          </p>
        </div>
        <div className="flex gap-3 mt-1">
          <select
            value={status}
            onChange={(e) => { setStatus(e.target.value); resetPage(); }}
            className={selectCls}
          >
            {STATUS_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>
          <select
            value={department}
            onChange={(e) => { setDepartment(e.target.value); resetPage(); }}
            className={selectCls}
          >
            <option value="">All departments</option>
            {departments.map((d: any) => (
              <option key={d.id} value={d.id}>{d.name}</option>
            ))}
          </select>
        </div>
      </div>

      {/* Empty state */}
      {!isLoading && approvals.length === 0 && status === "pending" && (
        <div className="rounded-xl border border-green-200 dark:border-green-800 bg-green-50 dark:bg-green-900/20 px-5 py-6 text-center">
          <p className="text-sm font-medium text-green-800 dark:text-green-300">
            ✓ No pending approvals — all agents are operating within policy.
          </p>
        </div>
      )}

      {/* Table */}
      {(isLoading || approvals.length > 0) && (
        <div className="rounded-xl border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-gray-50 dark:bg-gray-700/50">
                <tr>
                  <th className="text-left px-5 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Agent</th>
                  <th className="text-left px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Department</th>
                  <th className="text-left px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Status</th>
                  <th className="text-left px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Created</th>
                  <th className="text-left px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Resolved</th>
                  <th className="text-left px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Reviewer</th>
                  <th className="text-right px-4 py-2.5 text-xs font-medium text-gray-500 dark:text-gray-400">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100 dark:divide-gray-700">
                {isLoading ? (
                  <tr>
                    <td colSpan={7} className="px-5 py-8 text-center text-sm text-gray-400 dark:text-gray-500">
                      Loading…
                    </td>
                  </tr>
                ) : (
                  approvals.map((a: any) => (
                    <tr key={a.id} className="hover:bg-gray-50 dark:hover:bg-gray-700/30">
                      <td className="px-5 py-3 font-mono text-xs font-medium max-w-[200px] truncate" title={a.agent_id}>
                        {a.agent_id}
                      </td>
                      <td className="px-4 py-3 text-xs text-gray-500 dark:text-gray-400 capitalize">
                        {a.department}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={a.status} />
                      </td>
                      <td className="px-4 py-3 text-xs text-gray-400 dark:text-gray-500 whitespace-nowrap">
                        {a.created_at ? new Date(a.created_at).toLocaleString() : "—"}
                      </td>
                      <td className="px-4 py-3 text-xs text-gray-400 dark:text-gray-500 whitespace-nowrap">
                        {a.resolved_at ? new Date(a.resolved_at).toLocaleString() : "—"}
                      </td>
                      <td className="px-4 py-3 text-xs text-gray-500 dark:text-gray-400 font-mono max-w-[140px] truncate">
                        {a.reviewed_by ?? "—"}
                      </td>
                      <td className="px-4 py-3 text-right">
                        {a.status === "pending" && (
                          <div className="flex justify-end gap-2">
                            <button
                              onClick={(e) => { e.stopPropagation(); handleApprove(a.id); }}
                              disabled={approveMutation.isPending || denyMutation.isPending}
                              className={btnCls("approve")}
                            >
                              Approve
                            </button>
                            <button
                              onClick={(e) => { e.stopPropagation(); handleDeny(a.id); }}
                              disabled={approveMutation.isPending || denyMutation.isPending}
                              className={btnCls("deny")}
                            >
                              Deny
                            </button>
                          </div>
                        )}
                        {a.status !== "pending" && a.comment && (
                          <span className="text-xs text-gray-400 dark:text-gray-500 max-w-[160px] truncate block text-right" title={a.comment}>
                            {a.comment}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          {totalPages > 1 && (
            <div className="px-5 py-3 border-t border-gray-100 dark:border-gray-700 flex items-center justify-between text-sm">
              <span className="text-gray-500 dark:text-gray-400">
                {total.toLocaleString()} approval{total !== 1 ? "s" : ""} · page {page} of {totalPages}
              </span>
              <div className="flex gap-2">
                <button
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  disabled={page === 1}
                  className="px-3 py-1.5 rounded-lg border border-gray-300 dark:border-gray-600 text-xs font-medium disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
                >
                  Prev
                </button>
                <button
                  onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                  disabled={page >= totalPages}
                  className="px-3 py-1.5 rounded-lg border border-gray-300 dark:border-gray-600 text-xs font-medium disabled:opacity-40 hover:bg-gray-50 dark:hover:bg-gray-700 transition-colors"
                >
                  Next
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Non-empty, non-pending, no results */}
      {!isLoading && approvals.length === 0 && status !== "pending" && (
        <p className="text-sm text-gray-400 dark:text-gray-500">
          No approvals match the current filters.
        </p>
      )}
    </div>
  );
}
