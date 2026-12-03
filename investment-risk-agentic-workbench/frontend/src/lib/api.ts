export interface TraceStep {
  step: string;
  status: string;
  detail: string;
}

export interface AskResponse {
  run_id: string;
  answer: string;
  citations: string[];
  figures: Record<string, number>;
  needs_approval: boolean;
  grounded: boolean;
  trace: TraceStep[];
}

export interface ApprovalProposal {
  ticker: string;
  name: string;
  current_weight_pct: number;
  target_weight_pct: number;
  drift_pp: number;
  estimated_trade_usd: number;
  needs_approval: boolean;
  approval_id?: string;
}

export interface Approval {
  id: string;
  status: "PENDING" | "APPROVED" | "REJECTED";
  proposal: ApprovalProposal;
  decided_by: string | null;
  executed?: boolean;
}

const API_BASE =
  (import.meta as unknown as { env: Record<string, string | undefined> }).env
    .VITE_API_URL ?? "http://127.0.0.1:8765";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error((body as { error?: string }).error ?? `Request failed: ${response.status}`);
  }
  return (await response.json()) as T;
}

export function askQuestion(question: string): Promise<AskResponse> {
  return request<AskResponse>("/api/ask", {
    method: "POST",
    body: JSON.stringify({ question }),
  });
}

export function listApprovals(status?: string): Promise<{ approvals: Approval[] }> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  return request<{ approvals: Approval[] }>(`/api/approvals${query}`);
}

export function decideApproval(
  id: string,
  decision: "approve" | "reject",
): Promise<{ approval: Approval }> {
  return request<{ approval: Approval }>(`/api/approvals/${id}/${decision}`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}
