// Mirrors backend/app/schemas. Decimals and datetimes arrive as strings in JSON.

export type EmailStatus = "pending" | "drafted" | "needs_review" | "approved" | "rejected";
export type Decision = "accept" | "counter" | "decline";
export type LlmOutcome = "valid" | "invalid" | "error";

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface MeResponse {
  id: number;
  email: string;
  org_id: number;
}

export interface EmailCreate {
  from_email: string;
  subject: string;
  body: string;
}

export interface EmailRead {
  id: number;
  from_email: string;
  subject: string;
  body: string;
  received_at: string;
  status: EmailStatus;
  reviewed_by_user_id: number | null;
  reviewed_at: string | null;
  rejection_reason: string | null;
}

export interface LlmCallRead {
  id: number;
  provider: string;
  model: string;
  attempt: number;
  latency_ms: number;
  input_tokens: number | null;
  output_tokens: number | null;
  outcome: LlmOutcome;
  error_message: string | null;
  created_at: string;
}

export interface EmailDetail extends EmailRead {
  carrier_id: number | null;
  load_id: number | null;
  offered_rate: string | null;
  decision: Decision | null;
  counter_rate: string | null;
  draft_reply: string | null;
  review_reason: string | null;
  llm_calls: LlmCallRead[];
}
