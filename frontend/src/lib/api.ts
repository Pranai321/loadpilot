// The only module that calls fetch. Every backend request goes through here.
import type {
  CarrierCreate,
  CarrierRead,
  DashboardSummary,
  EmailCreate,
  EmailDetail,
  EmailRead,
  EmailStatus,
  LoadCreate,
  LoadListItem,
  LoadOffers,
  LoadOffersQueued,
  LoadRead,
  LoadStatus,
  MeResponse,
  TokenResponse,
} from "./types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const TOKEN_KEY = "loadpilot_token";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

// --- Token storage ---

export function getToken(): string | null {
  return window.localStorage.getItem(TOKEN_KEY);
}

function setToken(token: string): void {
  window.localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  window.localStorage.removeItem(TOKEN_KEY);
}

// Pages register how to go to /login, because only components can use the router.
type UnauthorizedHandler = () => void;
const unauthorizedHandlers = new Set<UnauthorizedHandler>();

export function onUnauthorized(handler: UnauthorizedHandler): () => void {
  unauthorizedHandlers.add(handler);
  return () => {
    unauthorizedHandlers.delete(handler);
  };
}

// --- Error messages ---

interface ValidationIssue {
  loc: (string | number)[];
  msg: string;
}

function isValidationIssue(value: unknown): value is ValidationIssue {
  if (typeof value !== "object" || value === null) return false;
  const issue = value as Record<string, unknown>;
  return Array.isArray(issue.loc) && typeof issue.msg === "string";
}

function describeError(status: number, body: unknown): string {
  if (status === 503) {
    return "The AI agent is not configured on the server (OpenAI is not set up).";
  }
  const detail =
    typeof body === "object" && body !== null ? (body as Record<string, unknown>).detail : null;
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail) && detail.every(isValidationIssue)) {
    // FastAPI 422: [{loc: ["body", "reason"], msg: "..."}]
    return detail
      .map((issue) => {
        const field = issue.loc.filter((part) => part !== "body").join(".");
        return field ? `${field}: ${issue.msg}` : issue.msg;
      })
      .join("\n");
  }
  return `Request failed (${status}).`;
}

// --- Requests ---

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  json?: unknown;
  form?: URLSearchParams;
  authenticated?: boolean;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", json, form, authenticated = true } = options;
  const headers: Record<string, string> = {};
  let body: string | undefined;

  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form !== undefined) {
    headers["Content-Type"] = "application/x-www-form-urlencoded";
    body = form.toString();
  }
  if (authenticated) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { method, headers, body });
  } catch {
    throw new ApiError(`Cannot reach the API at ${API_URL}. Is the backend running?`, 0);
  }

  const data: unknown = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && authenticated) {
      clearToken();
      unauthorizedHandlers.forEach((handler) => handler());
    }
    throw new ApiError(describeError(response.status, data), response.status);
  }
  return data as T;
}

// --- Endpoints ---

export async function login(email: string, password: string): Promise<void> {
  const form = new URLSearchParams({ username: email, password });
  const token = await request<TokenResponse>("/api/auth/login", {
    method: "POST",
    form,
    authenticated: false,
  });
  setToken(token.access_token);
}

export function logout(): void {
  clearToken();
}

export function me(): Promise<MeResponse> {
  return request<MeResponse>("/api/auth/me");
}

// The backend returns at most 100 rows per list request.
const LIST_LIMIT = "100";

export interface EmailFilters {
  status?: EmailStatus;
  loadId?: number;
  carrierId?: number;
}

export function listEmails(filters: EmailFilters = {}): Promise<EmailRead[]> {
  const query = new URLSearchParams({ limit: LIST_LIMIT });
  if (filters.status) query.set("status", filters.status);
  if (filters.loadId !== undefined) query.set("load_id", String(filters.loadId));
  if (filters.carrierId !== undefined) query.set("carrier_id", String(filters.carrierId));
  return request<EmailRead[]>(`/api/emails?${query.toString()}`);
}

export function getEmail(id: number): Promise<EmailDetail> {
  return request<EmailDetail>(`/api/emails/${id}`);
}

export function createEmail(data: EmailCreate): Promise<EmailRead> {
  return request<EmailRead>("/api/emails", { method: "POST", json: data });
}

export function approveEmail(id: number, replyText?: string): Promise<EmailDetail> {
  return request<EmailDetail>(`/api/emails/${id}/approve`, {
    method: "POST",
    json: { reply_text: replyText ?? null },
  });
}

export function rejectEmail(id: number, reason: string): Promise<EmailDetail> {
  return request<EmailDetail>(`/api/emails/${id}/reject`, {
    method: "POST",
    json: { reason },
  });
}

export function getDashboardSummary(): Promise<DashboardSummary> {
  return request<DashboardSummary>("/api/dashboard/summary");
}

export interface LoadFilters {
  status?: LoadStatus;
  carrierId?: number;
}

export function listLoads(filters: LoadFilters = {}): Promise<LoadListItem[]> {
  const query = new URLSearchParams({ limit: LIST_LIMIT });
  if (filters.status) query.set("status", filters.status);
  if (filters.carrierId !== undefined) query.set("carrier_id", String(filters.carrierId));
  return request<LoadListItem[]>(`/api/loads?${query.toString()}`);
}

export function getLoad(id: number): Promise<LoadRead> {
  return request<LoadRead>(`/api/loads/${id}`);
}

export function createLoad(data: LoadCreate): Promise<LoadRead> {
  return request<LoadRead>("/api/loads", { method: "POST", json: data });
}

export function updateLoadStatus(id: number, status: LoadStatus): Promise<LoadRead> {
  return request<LoadRead>(`/api/loads/${id}`, { method: "PATCH", json: { status } });
}

export function listCarriers(): Promise<CarrierRead[]> {
  return request<CarrierRead[]>(`/api/carriers?limit=${LIST_LIMIT}`);
}

export function getCarrier(id: number): Promise<CarrierRead> {
  return request<CarrierRead>(`/api/carriers/${id}`);
}

export function createCarrier(data: CarrierCreate): Promise<CarrierRead> {
  return request<CarrierRead>("/api/carriers", { method: "POST", json: data });
}

/** Undo a carrier's opt-out, so it can get load offers again. */
export function undoOptOut(id: number): Promise<CarrierRead> {
  return request<CarrierRead>(`/api/carriers/${id}`, { method: "PATCH", json: { opted_out: false } });
}

export function getLoadOffers(loadId: number): Promise<LoadOffers> {
  return request<LoadOffers>(`/api/loads/${loadId}/offers`);
}

/** Queue an email offering the load to each carrier; the server sends them in the background. */
export function sendLoadOffers(loadId: number, carrierIds: number[]): Promise<LoadOffersQueued> {
  return request<LoadOffersQueued>(`/api/loads/${loadId}/offers`, {
    method: "POST",
    json: { carrier_ids: carrierIds },
  });
}
