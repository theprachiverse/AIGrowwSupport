export type DraftRoute =
  | "FACTUAL_LOOKUP"
  | "CANONICAL_REUSE"
  | "REFUSE_ADVICE"
  | "REFUSE_ACCOUNT"
  | "OUT_OF_DOMAIN"
  | "APP_TROUBLE"
  | "FALLBACK_NOT_COVERED"
  | string;

export type DraftStatus = "ready" | "flagged" | "approved" | "rejected";
export type QueueFilterStatus = "all" | DraftStatus | "queued";

export interface QueueQuestion {
  id: number;
  text: string;
  received_at: string;
  pii_redacted: boolean;
}

export interface QueueDraft {
  id: number;
  route: DraftRoute;
  status: DraftStatus;
  version: number;
  body: string;
  citation_url: string;
  footer: string;
  routing_note: string;
  explainer_code: string | null;
}

export interface ReviewerFlag {
  code: string;
  message: string;
  layer: "validator" | "llm" | "guard" | "privacy" | string;
}

export interface QueueItem {
  question: QueueQuestion;
  draft: QueueDraft | null;
  flags: ReviewerFlag[];
}

export interface EditDraftResponse {
  id: number;
  status: DraftStatus;
  version: number;
  body: string;
  decided_by: string | null;
  warnings: string[];
}

export interface WeeklyRunSummary {
  id: number;
  iso_year: number;
  iso_week: number;
  revision: number;
  status: string;
  step: string | null;
  attention_reason: string | null;
  stats: Record<string, unknown>;
}

export interface WeeklyTheme {
  id: number;
  label: string;
  description: string | null;
  review_count: number;
  rank: number;
  is_top3: boolean;
}

export interface WeeklyConfusion {
  statement: string;
  theme_id: number | null;
  evidence_review_ids: number[];
}

export interface PulseQuote {
  review_id: number;
  text: string | null;
  rating: number | null;
}

export interface WeeklyPulse {
  id: number;
  body: string;
  word_count: number;
  actions: string[];
  status: string;
  quotes: PulseQuote[];
}

export interface ExplainerBullet {
  text: string;
  chunk_id?: string;
  source_id?: string;
  source_label?: string;
}

export interface RepeatedQuestionSignal {
  cluster_id: number;
  canonical_text: string;
  count: number;
}

export interface WeeklyExplainerBrief {
  id: number;
  code: string | null;
  title: string;
  bullets: ExplainerBullet[];
  links: string[];
  status: string;
}

export interface WeeklyRunDetail extends WeeklyRunSummary {
  themes: WeeklyTheme[];
  confusion: WeeklyConfusion | null;
  pulse: WeeklyPulse | null;
  explainer: WeeklyExplainerBrief | null;
  actions: { id: number; type: string; status: string }[];
  repeated_questions?: RepeatedQuestionSignal[];
}

export interface ThemeReview {
  id: number;
  date: string;
  rating: number | null;
  text: string;
  distance: number;
}

export interface ThemeReviewsResponse {
  total: number;
  reviews: ThemeReview[];
}

export interface UploadReviewsResponse {
  upload_id: number;
  rows_total: number;
  rows_kept: number;
  rows_dropped_pii: number;
  rows_duplicate: number;
}

export type PendingActionType =
  | "GDOC_APPEND_PULSE"
  | "GDOC_APPEND_EXPLAINER"
  | "GMAIL_DRAFT_PULSE"
  | "GMAIL_SEND_PULSE"
  | "PUBLISH_CANONICAL_EXPLAINER"
  | string;

export type PendingActionStatus =
  | "awaiting_approval"
  | "approved"
  | "executing"
  | "executed"
  | "failed"
  | "needs_verification"
  | "rejected"
  | "expired";

export interface ActionValidator {
  name: string;
  passed: boolean;
  detail: string;
}

export interface ActionSendInfo {
  enabled: boolean;
  can_send: boolean;
  action_id: number | null;
  status: string | null;
  url: string | null;
}

export interface PendingActionItem {
  id: number;
  type: PendingActionType;
  status: PendingActionStatus;
  error: string | null;
  external_ref: string | null;
  /** Where a person reviews the result: the Google Doc, the Gmail draft, the sent folder. */
  external_url?: string | null;
  /** For an executed Gmail draft: whether it may be sent, or what already happened to the send. */
  send?: ActionSendInfo | null;
  weekly_run: { iso_year: number; iso_week: number } | null;
  destination: {
    kind: "google_doc" | "gmail_draft" | "internal" | string;
    heading?: string | null;
    doc_title?: string | null;
    doc_url?: string | null;
    /** No document configured: one is created when the first doc action is approved. */
    new_doc?: boolean | null;
    to?: string[] | string | null;
    subject?: string | null;
  };
  payload_preview: string;
  /** The exact HTML of an email action, shown in a sandboxed frame so the approver sees what will be sent. */
  payload_html?: string | null;
  payload_hash: string;
  validators: ActionValidator[];
  approved_by: string | null;
}

export interface SourceItem {
  id: string;
  url: string;
  title: string;
  publisher: "AMC" | "AMFI" | "SEBI" | "GROWW" | string;
  kind: "corpus" | "educational" | string;
  volatility: "stable" | "volatile" | "mixed" | string;
  m1_status: string;
  refresh_mode?: "auto" | "manual" | string;
  last_checked_at?: string | null;
  status?: "active" | "fetch_failed" | string;
  chunk_count?: number;
  content_hash?: string | null;
}

export interface ClaimEvidence {
  id: number;
  text: string;
  chunk_id: string;
  chunk_text: string | null;
  source_url: string | null;
  source_title: string | null;
  as_of: string | null;
  section?: string | null;
  publisher?: string | null;
  content_hash?: string | null;
  last_checked_at?: string | null;
}

export interface ExplainerUsagePreview {
  question_id: number;
  question_text: string;
  similarity: number;
}

export interface CanonicalExplainer {
  id: number;
  code: string | null;
  title: string;
  status: "draft" | "pending_approval" | "published" | "rejected" | "superseded" | "retired" | string;
  bullets: ExplainerBullet[];
  links: string[];
  published_at: string | null;
  times_reused: number;
  retired_reason?: string | null;
  recent_usages?: ExplainerUsagePreview[];
}

export interface MetricsResponse {
  jobs: Record<string, number>;
  drafts: Record<string, number>;
  actions: Record<string, number>;
  last_weekly_run: { iso_year: number; iso_week: number; status: string } | null;
}

export interface MeResponse {
  email: string;
  role: "approver" | "support";
}
