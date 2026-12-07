import type {
  AnomalyDetail,
  AnomalyListItem,
  HealthResponse,
  Page,
  SessionDetail,
  SessionListItem,
  SummaryResponse,
  UserDetail,
  UserListItem,
} from "./types";

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function request<T>(path: string, params?: Record<string, unknown>): Promise<T> {
  const url = new URL(path, BASE_URL);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return read<T>(await fetch(url.toString()));
}

export async function post<T>(path: string, body: unknown = {}): Promise<T> {
  return read<T>(
    await fetch(new URL(path, BASE_URL).toString(), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
}

async function read<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    throw new ApiError(res.status, body.detail ?? res.statusText);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<HealthResponse>("/health"),
  summary: () => request<SummaryResponse>("/api/summary"),

  listSessions: (params: {
    limit?: number;
    offset?: number;
    user_id?: number;
    is_active?: boolean;
    persona?: string;
  }) => request<Page<SessionListItem>>("/api/sessions", params),
  getSession: (sessionId: number) =>
    request<SessionDetail>(`/api/sessions/${sessionId}`),

  listAnomalies: (params: {
    limit?: number;
    offset?: number;
    band?: string;
    min_score?: number;
    model_version?: string;
    user_id?: number;
  }) => request<Page<AnomalyListItem>>("/api/anomalies", params),
  getAnomaly: (sessionId: number) =>
    request<AnomalyDetail>(`/api/anomalies/${sessionId}`),

  listUsers: (params: { limit?: number; offset?: number; persona?: string }) =>
    request<Page<UserListItem>>("/api/users", params),
  getUser: (userId: number, params?: { recent_limit?: number }) =>
    request<UserDetail>(`/api/users/${userId}`, params),
};
