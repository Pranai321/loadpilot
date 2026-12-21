// Mirrors backend/app/schemas. Decimals and datetimes arrive as strings in JSON.

export type EmailStatus =
  | "pending"
  | "drafted"
  | "needs_review"
  | "approved"
  | "rejected"
  | "auto_replied";
export type Decision = "accept" | "counter" | "decline";
export type LlmOutcome = "valid" | "invalid" | "error";
export type ReplyStatus = "queued" | "sending" | "sent" | "failed";
export type LoadStatus = "open" | "covered" | "delivered" | "cancelled";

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
  carrier_id: number | null;
  load_id: number | null;
  offered_rate: string | null;
  decision: Decision | null;
  counter_rate: string | null;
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

export interface ReplyRead {
  status: ReplyStatus;
  to_email: string;
  error: string | null;
  sent_at: string | null;
}

export interface ConversationMessage {
  who: "carrier" | "us";
  text: string;
  price: string | null;
  time: string;
}

export interface EmailDetail extends EmailRead {
  /** The body without the earlier messages it quotes; empty if it only quotes. */
  new_text: string;
  draft_reply: string | null;
  review_reason: string | null;
  llm_calls: LlmCallRead[];
  /** Where an approval would send the reply; null when it would not be emailed. */
  reply_to: string | null;
  reply: ReplyRead | null;
  /** The earlier messages of this carrier about this load, oldest first. */
  conversation: ConversationMessage[];
  /** For a counter: which one it is, out of max_replies. */
  reply_number: number | null;
  max_replies: number;
  newer_email_id: number | null;
}

// --- Carriers ---

export interface CarrierCreate {
  name: string;
  mc_number: string;
  email: string;
}

export interface CarrierRead {
  id: number;
  name: string;
  mc_number: string;
  email: string;
  created_at: string;
  /** The carrier replied STOP: it gets no more load offers. */
  opted_out: boolean;
}

// --- Load offers ---

export type OfferSkipReason = "Opted out" | "Already offered";

export interface LoadOffersQueued {
  /** Carrier ids. */
  queued: number[];
  skipped: { carrier_id: number; reason: OfferSkipReason }[];
}

export interface LoadOfferRead {
  carrier_id: number;
  carrier_name: string;
  to_email: string;
  rate: string;
  status: ReplyStatus;
  created_at: string;
  sent_at: string | null;
  error: string | null;
}

export interface LoadOffers {
  /** False when this brokerage's emails are not sent, so new offers are refused. */
  sending_enabled: boolean;
  offers: LoadOfferRead[];
}

// --- Loads ---

// Rates are Decimals on the backend; strings keep their exact value.
export interface LoadCreate {
  reference_number: string;
  origin: string;
  destination: string;
  pickup_date: string;
  posted_rate: string;
  max_rate: string;
  status?: LoadStatus;
  carrier_id?: number | null;
}

export interface LoadUpdate {
  reference_number?: string;
  origin?: string;
  destination?: string;
  pickup_date?: string;
  posted_rate?: string;
  max_rate?: string;
  status?: LoadStatus;
  carrier_id?: number | null;
}

export interface LoadRead {
  id: number;
  reference_number: string;
  origin: string;
  destination: string;
  pickup_date: string;
  posted_rate: string;
  max_rate: string;
  status: LoadStatus;
  carrier_id: number | null;
  created_at: string;
}

export interface LoadListItem extends LoadRead {
  offer_count: number;
  carrier_name: string | null;
}

// --- Dashboard ---

export interface LoadCounts {
  total: number;
  open: number;
  covered: number;
  delivered: number;
  cancelled: number;
}

export interface OfferCounts {
  pending: number;
  needs_review: number;
  drafted: number;
  approved: number;
  rejected: number;
  auto_replied: number;
}

export interface ActivityItem {
  id: number;
  from_email: string;
  subject: string;
  status: EmailStatus;
  decision: Decision | null;
  offered_rate: string | null;
  counter_rate: string | null;
  received_at: string;
  load_reference_number: string | null;
  carrier_name: string | null;
}

export interface DashboardSummary {
  loads: LoadCounts;
  offers: OfferCounts;
  recent_activity: ActivityItem[];
}
