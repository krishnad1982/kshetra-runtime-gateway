import axios from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000",
});

// ── Metrics ──────────────────────────────────────────────────────────────────
export const fetchMetricsSummary = (department?: string) =>
  api.get("/api/v1/metrics/summary", { params: { department } }).then((r) => r.data);

export const fetchMetricsTrend = (days = 7, department?: string) =>
  api.get("/api/v1/metrics/trend", { params: { days, department } }).then((r) => r.data);

// ── Events ────────────────────────────────────────────────────────────────────
export const fetchEvents = (params: {
  page: number;
  page_size: number;
  agent_id?: string;
  severity?: string;
  decision?: string;
  department?: string;
}) => api.get("/api/v1/events", { params }).then((r) => r.data);

// ── Violations ────────────────────────────────────────────────────────────────
export const fetchViolations = (params: {
  page: number;
  page_size: number;
  agent_id?: string;
  severity?: string;
  department?: string;
}) => api.get("/api/v1/violations", { params }).then((r) => r.data);

// ── Agents ────────────────────────────────────────────────────────────────────
export const fetchAgents = (params?: {
  page?: number;
  page_size?: number;
  department?: string;
}) => api.get("/api/v1/agents", { params }).then((r) => r.data);

export const fetchAgentStats = (agentId: string) =>
  api.get(`/api/v1/agents/${agentId}/stats`).then((r) => r.data);

export const fetchAgentHealthScore = (agentId: string) =>
  api.get(`/api/v1/agents/${agentId}/health-score`).then((r) => r.data);

// ── Departments ───────────────────────────────────────────────────────────────
export const fetchDepartments = () =>
  api.get("/api/v1/departments").then((r) => r.data);

export const fetchDepartment = (deptId: string) =>
  api.get(`/api/v1/departments/${deptId}`).then((r) => r.data);

// ── Policy Observatory ────────────────────────────────────────────────────────
export const fetchPolicyObservatory = (params?: {
  department?: string;
  agent_id?: string;
  days?: number;
}) => api.get("/api/v1/policy-observatory", { params }).then((r) => r.data);

// ── Policies (legacy CRUD — kept for API compat) ──────────────────────────────
export const fetchPolicies = () =>
  api.get("/api/v1/policies").then((r) => r.data);

export const createPolicy = (data: { id: string; content: object }) =>
  api.post("/api/v1/policies", data).then((r) => r.data);

export const updatePolicy = (id: string, data: { id: string; content: object }) =>
  api.put(`/api/v1/policies/${id}`, data).then((r) => r.data);

export const deletePolicy = (id: string) =>
  api.delete(`/api/v1/policies/${id}`).then((r) => r.data);

// ── Approvals ─────────────────────────────────────────────────────────────────
export const fetchApprovals = (params?: {
  department?: string;
  status?: string;
  page?: number;
  page_size?: number;
}) => api.get("/api/v1/approvals", { params }).then((r) => r.data);

export const approveRequest = (id: string, comment?: string) =>
  api.post(`/api/v1/approvals/${id}/approve`, { comment }).then((r) => r.data);

export const denyRequest = (id: string, reason?: string) =>
  api.post(`/api/v1/approvals/${id}/deny`, { reason }).then((r) => r.data);

// ── Config / DSN ──────────────────────────────────────────────────────────────
export const fetchHealth = () =>
  api.get("/api/v1/health").then((r) => r.data);

export const createDSN = (team: string) =>
  api.post("/api/v1/config/dsn", { team }).then((r) => r.data);

// ── Trust Map (M9) ────────────────────────────────────────────────────────────
export const fetchTrustMap = (days = 30) =>
  api.get("/api/v1/trust-map", { params: { days } }).then((r) => r.data);

export const fetchAgentTrustScore = (id: string) =>
  api.get(`/api/v1/agents/${id}/trust-score`).then((r) => r.data);

export const fetchImpersonationAlerts = (resolved?: boolean) =>
  api.get("/api/v1/impersonation-alerts", { params: resolved !== undefined ? { resolved } : undefined }).then((r) => r.data);

export const registerAgentIdentity = (id: string, body: { did?: string; trust_score?: number; ring_level?: number }) =>
  api.post(`/api/v1/agents/${id}/register`, body).then((r) => r.data);

// ── Runtime Rings (M10) ───────────────────────────────────────────────────────
export const fetchAgentRing = (id: string) =>
  api.get(`/api/v1/agents/${id}/ring`).then((r) => r.data);

export const assignRing = (id: string, ring_level: number) =>
  api.post(`/api/v1/agents/${id}/ring`, { ring_level }).then((r) => r.data);

export const triggerKillSwitch = (id: string, action: string, reason?: string) =>
  api.post(`/api/v1/agents/${id}/kill-switch`, { action, reason }).then((r) => r.data);

export const fetchKillHistory = (id: string, page = 1, page_size = 20) =>
  api.get(`/api/v1/agents/${id}/kill-history`, { params: { page, page_size } }).then((r) => r.data);

// ── SRE Console (M11) ─────────────────────────────────────────────────────────
export const fetchSRESummary = () =>
  api.get("/api/v1/sre/summary").then((r) => r.data);

export const fetchAgentSLO = (id: string) =>
  api.get(`/api/v1/agents/${id}/slo`).then((r) => r.data);

export const defineAgentSLO = (id: string, body: { metric: string; target: number; window_days?: number }) =>
  api.post(`/api/v1/agents/${id}/slo`, body).then((r) => r.data);

export const fetchCircuitBreaker = (id: string) =>
  api.get(`/api/v1/agents/${id}/circuit-breaker`).then((r) => r.data);

export const actCircuitBreaker = (id: string, action: "trip" | "reset") =>
  api.post(`/api/v1/agents/${id}/circuit-breaker`, { action }).then((r) => r.data);

// ── Compliance (M12) ──────────────────────────────────────────────────────────
export const fetchComplianceReport = (params?: { framework?: string; days?: number; department?: string }) =>
  api.get("/api/v1/compliance/report", { params }).then((r) => r.data);

export const downloadEvidencePack = (params?: { days?: number; department?: string }) =>
  api.get("/api/v1/compliance/evidence-pack", { params }).then((r) => r.data);

// ── WebSocket base URL ─────────────────────────────────────────────────────────
export const WS_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000"
).replace(/^http/, "ws");
