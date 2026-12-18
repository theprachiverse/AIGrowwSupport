/**
 * In-memory stand-in for the API, used only when NEXT_PUBLIC_DEMO_MODE=true (local UI work, screenshots).
 * It is never selected automatically: a signed-out visitor to a real deployment gets a sign-in screen, not fake data.
 * The routing here is a rough imitation of the real pipeline; the backend is the authority on every decision.
 */
import {
  INITIAL_CLAIMS_BY_DRAFT,
  INITIAL_EXPLAINERS,
  INITIAL_PENDING_ACTIONS,
  INITIAL_QUEUE_ITEMS,
  INITIAL_SOURCES,
  INITIAL_THEME_REVIEWS,
  INITIAL_WEEKLY_RUNS,
  computeDemoMetrics,
  toRunSummary,
} from "@/lib/mockData";
import { detectClientPii, redactClientPreview } from "@/lib/pii";
import { ApiError } from "@/lib/errors";
import type {
  CanonicalExplainer,
  ClaimEvidence,
  EditDraftResponse,
  MetricsResponse,
  PendingActionItem,
  QueueItem,
  SourceItem,
  ThemeReviewsResponse,
  UploadReviewsResponse,
  WeeklyRunDetail,
  WeeklyRunSummary,
} from "@/lib/types";

const state = {
  queue: structuredClone(INITIAL_QUEUE_ITEMS),
  runs: structuredClone(INITIAL_WEEKLY_RUNS),
  actions: structuredClone(INITIAL_PENDING_ACTIONS),
  explainers: structuredClone(INITIAL_EXPLAINERS),
  sources: structuredClone(INITIAL_SOURCES),
  claimsByDraft: structuredClone(INITIAL_CLAIMS_BY_DRAFT),
  nextQuestionId: 43,
  nextRunId: 15,
};

export const DEMO_USER = { email: "demo.reviewer@example.com", role: "approver" as const };

export const demo = {
  me: async () => DEMO_USER,

  async fetchQueueByStatus(status: string): Promise<QueueItem[]> {
    if (status === "queued") return state.queue.filter((item) => item.draft === null);
    return state.queue.filter((item) => item.draft?.status === status);
  },

  async fetchAllQueueItems(): Promise<QueueItem[]> {
    return [...state.queue];
  },

  async submitQuestion(text: string): Promise<{ id: number; pii_redacted: boolean }> {
    const trimmed = text.trim();
    if (trimmed.length < 3) {
      throw new ApiError(422, { detail: "Question must be at least 3 characters." });
    }
    const { text: cleanText, redactedKinds } = redactClientPreview(trimmed);
    const id = state.nextQuestionId++;
    const lower = cleanText.toLowerCase();
    const isAdvice = /\b(better|best|should i invest|which fund|recommend|outperform)\b/i.test(lower);
    const isExitLoad = /exit\s*load|redeem|redemption|mid[\s-]*cap/i.test(lower);

    const newItem: QueueItem = {
      question: {
        id,
        text: cleanText,
        received_at: new Date().toISOString(),
        pii_redacted: redactedKinds.length > 0,
      },
      draft: {
        id,
        route: isAdvice ? "REFUSE_ADVICE" : isExitLoad ? "CANONICAL_REUSE" : "FACTUAL_LOOKUP",
        status: isAdvice ? "flagged" : "ready",
        version: 1,
        body: isAdvice
          ? "I cannot recommend or compare specific mutual funds for your portfolio, as that constitutes personalized investment advice. You can review category risk and suitability guidelines in the AMFI Investor Corner before consulting a SEBI-registered investment advisor."
          : isExitLoad
            ? "HDFC Mid-Cap Opportunities Fund levies an exit load of 1.00% if units are redeemed or switched out within 1 year from the date of allotment. No exit load applies for redemptions made after 1 year."
            : "Per official mutual fund disclosures, scheme features including minimum SIP amount, KYC validation, and load structures are governed by the scheme's KIM and SEBI circulars. Please inspect the linked official source for complete schedule details.",
        citation_url: isAdvice
          ? "https://www.amfiindia.com/investor-corner"
          : isExitLoad
            ? "https://www.hdfcfund.com/kim/mid-cap-opportunities"
            : "https://groww.in/help/mutual-funds/kyc",
        footer: "Last updated: 06 Dec 2026 · Facts only, not investment advice.",
        routing_note: isAdvice
          ? "Route: REFUSE_ADVICE · Guard: deterministic advice/suitability guard · Review: 1 compliance flag"
          : isExitLoad
            ? "Route: CANONICAL_REUSE · Agents: Orchestrator → Agentic RAG → Reviewer · Corpus tool calls: 0 (reused CE-2026-W49-01, sim 0.92) · Review: 0 flags"
            : "Route: FACTUAL_LOOKUP · Agents: Orchestrator → Agentic RAG (2 corpus calls) → Reviewer · Review: 0 flags",
        explainer_code: !isAdvice && isExitLoad ? "CE-2026-W49-01" : null,
      },
      flags: [
        ...(isAdvice ? [{ code: "advice_request", message: "Flagged: User asked for advice", layer: "guard" }] : []),
        ...(redactedKinds.length > 0
          ? [{ code: "pii_redacted", message: "PII removed from question", layer: "privacy" }]
          : []),
      ],
    };
    state.queue = [newItem, ...state.queue];
    state.claimsByDraft[id] = state.claimsByDraft[isExitLoad ? 42 : 40];
    return { id, pii_redacted: redactedKinds.length > 0 };
  },

  async importQuestionsCsv(file: File): Promise<{ created: number; skipped: number }> {
    const content = await file.text();
    const lines = content.split(/\r?\n/).filter((l) => l.trim().length > 0);
    const dataRows = Math.max(0, lines.length - 1);
    for (const line of lines.slice(1, 6)) {
      const q = line.replace(/^"|"$/g, "").trim();
      if (q.length >= 3) await demo.submitQuestion(q);
    }
    return { created: Math.min(dataRows, 5), skipped: Math.max(0, dataRows - 5) };
  },

  async editDraft(draftId: number, body: string): Promise<EditDraftResponse> {
    const pii = detectClientPii(body);
    if (pii.length > 0) {
      throw new ApiError(422, {
        detail: `draft edit contains PII of types [${pii.map((p) => `'${p.kind}'`).join(", ")}]`,
      });
    }
    const item = state.queue.find((q) => q.draft?.id === draftId);
    if (!item || !item.draft) throw new ApiError(404, { detail: "draft not found" });
    item.draft.body = body;
    item.draft.version += 1;
    return {
      id: item.draft.id,
      status: item.draft.status,
      version: item.draft.version,
      body: item.draft.body,
      decided_by: null,
      warnings: [],
    };
  },

  async approveDraft(draftId: number): Promise<void> {
    const item = state.queue.find((q) => q.draft?.id === draftId);
    if (!item || !item.draft) throw new ApiError(404, { detail: "draft not found" });
    if (item.draft.status === "approved" || item.draft.status === "rejected") {
      throw new ApiError(409, { detail: "draft already decided" });
    }
    item.draft.status = "approved";
  },

  async rejectDraft(draftId: number, reason: string): Promise<void> {
    const item = state.queue.find((q) => q.draft?.id === draftId);
    if (!item || !item.draft) throw new ApiError(404, { detail: "draft not found" });
    if (!reason.trim()) throw new ApiError(422, { detail: "Rejection reason is required" });
    item.draft.status = "rejected";
  },

  async fetchWeeklyRuns(): Promise<WeeklyRunSummary[]> {
    return state.runs.map(toRunSummary);
  },

  async fetchWeeklyRunDetail(runId: number): Promise<WeeklyRunDetail> {
    const found = state.runs.find((r) => r.id === runId);
    if (!found) throw new ApiError(404, { detail: "run not found" });
    return structuredClone(found);
  },

  async triggerWeeklyRun(payload: {
    iso_year?: number;
    iso_week?: number;
  }): Promise<{ job_id: number; iso_year: number; iso_week: number }> {
    return {
      job_id: state.nextRunId++,
      iso_year: payload.iso_year ?? 2026,
      iso_week: payload.iso_week ?? 49,
    };
  },

  async uploadReviewsCsv(file: File): Promise<UploadReviewsResponse> {
    const content = await file.text();
    const lines = Math.max(1, content.split(/\r?\n/).filter((l) => l.trim()).length - 1);
    return {
      upload_id: Date.now(),
      rows_total: lines,
      rows_kept: Math.max(1, lines - 2),
      rows_dropped_pii: lines > 2 ? 1 : 0,
      rows_duplicate: lines > 3 ? 1 : 0,
    };
  },

  async fetchThemeReviews(themeId: number): Promise<ThemeReviewsResponse> {
    return (
      INITIAL_THEME_REVIEWS[themeId] ?? {
        total: 1,
        reviews: [
          {
            id: 8800 + themeId,
            date: "2026-12-03",
            rating: 2,
            text: "Traced Play Store review linked to this theme cluster.",
            distance: 0.15,
          },
        ],
      }
    );
  },

  async fetchActions(status: string): Promise<PendingActionItem[]> {
    return state.actions.filter((a) => a.status === status);
  },

  async fetchAllActions(): Promise<PendingActionItem[]> {
    return [...state.actions];
  },

  async approveAction(actionId: number, payloadHash: string): Promise<{ id: number; status: string }> {
    const action = state.actions.find((a) => a.id === actionId);
    if (!action) throw new ApiError(404, { detail: "action not found" });
    if (action.status !== "awaiting_approval" || action.payload_hash !== payloadHash) {
      throw new ApiError(409, { detail: "action changed, already decided, or expired; reload and review again" });
    }
    action.status = "executed";
    action.approved_by = DEMO_USER.email;
    action.external_ref = `mock-exec-${action.id}`;
    return { id: action.id, status: "executed" };
  },

  async sendAction(_draftId: number, _payloadHash: string): Promise<{ id: number; status: string; draft_id: number }> {
    throw new ApiError(409, { detail: "Sending is not available in demo mode" });
  },

  async rejectAction(actionId: number): Promise<{ id: number; status: string }> {
    const action = state.actions.find((a) => a.id === actionId);
    if (!action) throw new ApiError(404, { detail: "action not found" });
    if (action.status !== "awaiting_approval") throw new ApiError(409, { detail: "action already decided" });
    action.status = "rejected";
    return { id: action.id, status: "rejected" };
  },

  async markActionVerified(
    actionId: number,
    outcome: "executed" | "not_executed"
  ): Promise<{ id: number; status: string }> {
    const action = state.actions.find((a) => a.id === actionId);
    if (!action) throw new ApiError(404, { detail: "action not found" });
    action.status = outcome === "executed" ? "executed" : "awaiting_approval";
    return { id: action.id, status: action.status };
  },

  async fetchSources(): Promise<SourceItem[]> {
    return [...state.sources];
  },

  async fetchClaims(params: { draftId?: number }): Promise<ClaimEvidence[]> {
    if (params.draftId != null) return state.claimsByDraft[params.draftId] ?? state.claimsByDraft[42];
    return state.claimsByDraft[42];
  },

  async fetchExplainers(status?: string): Promise<CanonicalExplainer[]> {
    return status ? state.explainers.filter((e) => e.status === status) : [...state.explainers];
  },

  async retireExplainer(explainerId: number, reason: string): Promise<{ id: number; status: string }> {
    const pii = detectClientPii(reason);
    if (pii.length > 0) {
      throw new ApiError(422, { detail: `retire reason contains PII of types [${pii.map((p) => p.kind).join(", ")}]` });
    }
    const ex = state.explainers.find((e) => e.id === explainerId);
    if (!ex || ex.status !== "published") {
      throw new ApiError(409, { detail: "only a published explainer can be retired" });
    }
    ex.status = "retired";
    ex.retired_reason = reason;
    return { id: ex.id, status: "retired" };
  },

  async fetchMetrics(): Promise<MetricsResponse> {
    return computeDemoMetrics(state.queue, state.actions, state.runs);
  },
};
