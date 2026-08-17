export type ApiError = Error & { status?: number };

export type User = { id: string; email: string; is_admin: boolean };
export type Citation = {
  source_system: "lightrag" | "cognee";
  source_id_or_uri: string;
  excerpt: string;
  rank: number | null;
  score: number | null;
};
export type ResearchResult = {
  answer: string;
  status: "complete" | "degraded" | "no_evidence";
  uncertainty: number;
  reasons: string[];
  citations: Citation[];
  correlation_id: string;
  trace_id: string;
};
export type ProposalSummary = {
  id: string;
  action_type: string;
  payload_preview: Record<string, unknown>;
  payload_hash: string;
  reason: string;
  status: string;
  created_by_actor: string;
  created_at: string;
  expires_at: string;
};
export type Proposal = ProposalSummary & {
  payload: Record<string, unknown>;
  evidence: Record<string, unknown>;
  created_by_user_id: string | null;
  approved_by_user_id: string | null;
  rejection_reason: string | null;
  execution_result: Record<string, unknown> | null;
  error_detail: string | null;
  correlation_id: string | null;
  trace_id: string | null;
  updated_at: string;
  audit_logs: AuditEvent[];
};
export type AuditEvent = {
  id: string;
  event_type: string;
  user_id: string | null;
  correlation_id: string | null;
  detail: Record<string, unknown>;
  created_at: string;
};

let refreshInFlight: Promise<boolean> | null = null;

async function refreshSession(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = fetch("/api/v1/auth/refresh", {
      method: "POST",
      credentials: "include",
    }).then((response) => response.ok).catch(() => false).finally(() => { refreshInFlight = null; });
  }
  return refreshInFlight;
}

async function request<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const response = await fetch(path, { ...init, credentials: "include", headers: { "Content-Type": "application/json", ...init.headers } });
  if (response.status === 401 && retry && !path.endsWith("/auth/refresh")) {
    if (await refreshSession()) return request<T>(path, init, false);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: unknown } | null;
    const error = new Error(typeof body?.detail === "string" ? body.detail : `Request failed (${response.status})`) as ApiError;
    error.status = response.status;
    throw error;
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  login: (email: string, password: string) => request<User>("/api/v1/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  me: () => request<User>("/api/v1/auth/me"),
  logout: () => request<void>("/api/v1/auth/logout", { method: "POST" }),
  research: (query: string, dataset = "default") => request<ResearchResult>("/api/v1/research", { method: "POST", body: JSON.stringify({ query, dataset }) }),
  proposals: (status?: string) => request<{ proposals: ProposalSummary[]; total: number }>(`/api/v1/proposals?limit=100${status ? `&status=${encodeURIComponent(status)}` : ""}`),
  proposal: (id: string) => request<Proposal>(`/api/v1/proposals/${id}`),
  approve: (id: string, reason?: string) => request<ProposalSummary>(`/api/v1/proposals/${id}/approve`, { method: "POST", body: JSON.stringify(reason ? { reason } : {}) }),
  reject: (id: string, reason: string) => request<ProposalSummary>(`/api/v1/proposals/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) }),
  audit: (eventType?: string) => request<{ events: AuditEvent[]; total: number }>(`/api/v1/audit?limit=100${eventType ? `&event_type=${encodeURIComponent(eventType)}` : ""}`),
  health: () => Promise.all([fetch("/health/live").then((r) => r.json()), fetch("/health/ready").then((r) => r.json())]) as Promise<[{ status: string; model: string }, { status: string; model: string }]>,
};
