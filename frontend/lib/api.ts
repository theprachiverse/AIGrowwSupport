"use client";

import { getSession, signIn } from "next-auth/react";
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

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, body: unknown) {
    const detail =
      typeof body === "object" && body !== null && "detail" in body
        ? (body as { detail: unknown }).detail
        : body;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => (typeof d === "object" && d && "msg" in d ? String(d.msg) : String(d))).join("; ")
          : `Request failed (${status})`;
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

// Stateful in-memory demo store used when NEXT_PUBLIC_DEMO_MODE=true or no live Google ID token is active.
const demoState = {
  queue: structuredClone(INITIAL_QUEUE_ITEMS),
  runs: structuredClone(INITIAL_WEEKLY_RUNS),
  actions: structuredClone(INITIAL_PENDING_ACTIONS),
  explainers: structuredClone(INITIAL_EXPLAINERS),
  sources: structuredClone(INITIAL_SOURCES),
  claimsByDraft: structuredClone(INITIAL_CLAIMS_BY_DRAFT),
  nextQuestionId: 43,
  nextRunId: 15,
};

export async function isDemoMode(): Promise<boolean> {
  if (process.env.NEXT_PUBLIC_DEMO_MODE === "true") return true;
  if (process.env.NEXT_PUBLIC_DEMO_MODE === "false") return false;
  const session = await getSession();
  return !session?.idToken;
}

async function rawFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const session = await getSession();
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (session?.idToken) {
    headers.set("Authorization", `Bearer ${session.idToken}`);
  }
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (res.status === 401) {
    await signIn("google");
    throw new ApiError(401, { detail: "Session expired; signing in again" });
  }
  if (!res.ok) {
    let body: unknown = { detail: res.statusText };
    try {
      body = await res.json();
    } catch {
      // ignore
    }
    throw new ApiError(res.status, body);
  }
  return (await res.json()) as T;
}

// ---------- Queue & Questions ----------

export async function fetchQueueByStatus(status: string): Promise<QueueItem[]> {
  if (await isDemoMode()) {
    if (status === "queued") {
      return demoState.queue.filter((item) => item.draft === null);
    }
    return demoState.queue.filter((item) => item.draft?.status === status);
  }
  return rawFetch<QueueItem[]>(`/queue?status=${encodeURIComponent(status)}`);
}

export async function fetchAllQueueItems(): Promise<QueueItem[]> {
  if (await isDemoMode()) {
    return [...demoState.queue];
  }
  const statuses = ["queued", "ready", "flagged", "approved", "rejected"];
  const results = await Promise.all(statuses.map((st) => fetchQueueByStatus(st)));
  return results.flat();
}

export async function submitQuestion(text: string): Promise<{ id: number; pii_redacted: boolean }> {
  if (await isDemoMode()) {
    const trimmed = text.trim();
    if (trimmed.length < 3) {
      throw new ApiError(422, { detail: "Question must be at least 3 characters." });
    }
    const { text: cleanText, redactedKinds } = redactClientPreview(trimmed);
    const id = demoState.nextQuestionId++;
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
        ...(isAdvice
          ? [{ code: "advice_request", message: "Flagged: User asked for advice", layer: "guard" }]
          : []),
        ...(redactedKinds.length > 0
          ? [{ code: "pii_redacted", message: "PII removed from question", layer: "privacy" }]
          : []),
      ],
    };
    demoState.queue = [newItem, ...demoState.queue];
    if (isExitLoad) {
      demoState.claimsByDraft[id] = demoState.claimsByDraft[42];
    } else {
      demoState.claimsByDraft[id] = demoState.claimsByDraft[40];
    }
    return { id, pii_redacted: redactedKinds.length > 0 };
  }
  return rawFetch<{ id: number; pii_redacted: boolean }>("/questions", {
    method: "POST",
    body: JSON.stringify({ text }),
  });
}

export async function importQuestionsCsv(file: File): Promise<{ created: number; skipped: number }> {
  if (await isDemoMode()) {
    const content = await file.text();
    const lines = content.split(/\r?\n/).filter((l) => l.trim().length > 0);
    const dataRows = Math.max(0, lines.length - 1);
    for (const line of lines.slice(1, 6)) {
      const q = line.replace(/^"|"$/g, "").trim();
      if (q.length >= 3) {
        await submitQuestion(q);
      }
    }
    return { created: Math.min(dataRows, 5), skipped: Math.max(0, dataRows - 5) };
  }
  const form = new FormData();
  form.append("file", file);
  return rawFetch<{ created: number; skipped: number }>("/questions/import", {
    method: "POST",
    body: form,
  });
}

// ---------- Draft Actions ----------

export async function editDraft(draftId: number, body: string): Promise<EditDraftResponse> {
  if (await isDemoMode()) {
    const pii = detectClientPii(body);
    if (pii.length > 0) {
      throw new ApiError(422, {
        detail: `draft edit contains PII of types [${pii.map((p) => `'${p.kind}'`).join(", ")}]`,
      });
    }
    const item = demoState.queue.find((q) => q.draft?.id === draftId);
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
  }
  return rawFetch<EditDraftResponse>(`/drafts/${draftId}`, {
    method: "PATCH",
    body: JSON.stringify({ body }),
  });
}

export async function approveDraft(draftId: number): Promise<void> {
  if (await isDemoMode()) {
    const item = demoState.queue.find((q) => q.draft?.id === draftId);
    if (!item || !item.draft) throw new ApiError(404, { detail: "draft not found" });
    if (item.draft.status === "approved" || item.draft.status === "rejected") {
      throw new ApiError(409, { detail: "draft already decided" });
    }
    item.draft.status = "approved";
    return;
  }
  await rawFetch(`/drafts/${draftId}/approve`, { method: "POST" });
}

export async function rejectDraft(draftId: number, reason: string): Promise<void> {
  if (await isDemoMode()) {
    const item = demoState.queue.find((q) => q.draft?.id === draftId);
    if (!item || !item.draft) throw new ApiError(404, { detail: "draft not found" });
    if (!reason.trim()) throw new ApiError(422, { detail: "Rejection reason is required" });
    item.draft.status = "rejected";
    return;
  }
  await rawFetch(`/drafts/${draftId}/reject`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

// ---------- Weekly Runs ----------

export async function fetchWeeklyRuns(): Promise<WeeklyRunSummary[]> {
  if (await isDemoMode()) {
    return demoState.runs.map(toRunSummary);
  }
  return rawFetch<WeeklyRunSummary[]>("/weekly-runs");
}

export async function fetchWeeklyRunDetail(runId: number): Promise<WeeklyRunDetail> {
  if (await isDemoMode()) {
    const found = demoState.runs.find((r) => r.id === runId);
    if (!found) throw new ApiError(404, { detail: "run not found" });
    return structuredClone(found);
  }
  return rawFetch<WeeklyRunDetail>(`/weekly-runs/${runId}`);
}

export async function triggerWeeklyRun(payload: {
  iso_year?: number;
  iso_week?: number;
  force?: boolean;
}): Promise<{ job_id: number; iso_year: number; iso_week: number }> {
  if (await isDemoMode()) {
    return {
      job_id: demoState.nextRunId++,
      iso_year: payload.iso_year ?? 2026,
      iso_week: payload.iso_week ?? 49,
    };
  }
  return rawFetch<{ job_id: number; iso_year: number; iso_week: number }>("/weekly-runs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function uploadReviewsCsv(file: File): Promise<UploadReviewsResponse> {
  if (await isDemoMode()) {
    const content = await file.text();
    const lines = Math.max(1, content.split(/\r?\n/).filter((l) => l.trim()).length - 1);
    return {
      upload_id: Date.now(),
      rows_total: lines,
      rows_kept: Math.max(1, lines - 2),
      rows_dropped_pii: lines > 2 ? 1 : 0,
      rows_duplicate: lines > 3 ? 1 : 0,
    };
  }
  const form = new FormData();
  form.append("file", file);
  return rawFetch<UploadReviewsResponse>("/weekly-runs/upload", {
    method: "POST",
    body: form,
  });
}

export async function fetchThemeReviews(
  themeId: number,
  limit = 50,
  offset = 0
): Promise<ThemeReviewsResponse> {
  if (await isDemoMode()) {
    const entry = INITIAL_THEME_REVIEWS[themeId] ?? {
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
    };
    return entry;
  }
  return rawFetch<ThemeReviewsResponse>(`/themes/${themeId}/reviews?limit=${limit}&offset=${offset}`);
}

// ---------- Approvals ----------

export async function fetchActions(status: string): Promise<PendingActionItem[]> {
  if (await isDemoMode()) {
    return demoState.actions.filter((a) => a.status === status);
  }
  return rawFetch<PendingActionItem[]>(`/actions?status=${encodeURIComponent(status)}`);
}

export async function fetchAllActions(): Promise<PendingActionItem[]> {
  if (await isDemoMode()) {
    return [...demoState.actions];
  }
  const statuses = ["awaiting_approval", "executed", "needs_verification", "rejected"];
  const results = await Promise.all(statuses.map((s) => fetchActions(s)));
  return results.flat();
}

export async function approveAction(actionId: number, payloadHash: string): Promise<{ id: number; status: string }> {
  if (await isDemoMode()) {
    const action = demoState.actions.find((a) => a.id === actionId);
    if (!action) throw new ApiError(404, { detail: "action not found" });
    if (action.status !== "awaiting_approval" || action.payload_hash !== payloadHash) {
      throw new ApiError(409, { detail: "action changed, already decided, or expired; reload and review again" });
    }
    action.status = "executed";
    action.approved_by = "priya.sharma@groww.in";
    action.external_ref = `mock-exec-${action.id}`;
    return { id: action.id, status: "executed" };
  }
  return rawFetch<{ id: number; status: string }>(`/actions/${actionId}/approve`, {
    method: "POST",
    body: JSON.stringify({ payload_hash: payloadHash }),
  });
}

export async function rejectAction(actionId: number): Promise<{ id: number; status: string }> {
  if (await isDemoMode()) {
    const action = demoState.actions.find((a) => a.id === actionId);
    if (!action) throw new ApiError(404, { detail: "action not found" });
    if (action.status !== "awaiting_approval") {
      throw new ApiError(409, { detail: "action already decided" });
    }
    action.status = "rejected";
    return { id: action.id, status: "rejected" };
  }
  return rawFetch<{ id: number; status: string }>(`/actions/${actionId}/reject`, {
    method: "POST",
  });
}

export async function markActionVerified(
  actionId: number,
  outcome: "executed" | "not_executed"
): Promise<{ id: number; status: string }> {
  if (await isDemoMode()) {
    const action = demoState.actions.find((a) => a.id === actionId);
    if (!action) throw new ApiError(404, { detail: "action not found" });
    action.status = outcome === "executed" ? "executed" : "awaiting_approval";
    return { id: action.id, status: action.status };
  }
  return rawFetch<{ id: number; status: string }>(`/actions/${actionId}/mark-verified`, {
    method: "POST",
    body: JSON.stringify({ outcome }),
  });
}

// ---------- Sources & Claims ----------

export async function fetchSources(): Promise<SourceItem[]> {
  if (await isDemoMode()) {
    return [...demoState.sources];
  }
  return rawFetch<SourceItem[]>("/sources");
}

export async function fetchClaims(params: { draftId?: number; explainerId?: number }): Promise<ClaimEvidence[]> {
  if (await isDemoMode()) {
    if (params.draftId != null) {
      return demoState.claimsByDraft[params.draftId] ?? demoState.claimsByDraft[42];
    }
    return demoState.claimsByDraft[42];
  }
  const qs =
    params.draftId != null
      ? `draft_id=${params.draftId}`
      : `explainer_id=${params.explainerId ?? ""}`;
  return rawFetch<ClaimEvidence[]>(`/claims?${qs}`);
}

// ---------- Canonical Explainers ----------

export async function fetchExplainers(status?: string): Promise<CanonicalExplainer[]> {
  if (await isDemoMode()) {
    return status
      ? demoState.explainers.filter((e) => e.status === status)
      : [...demoState.explainers];
  }
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return rawFetch<CanonicalExplainer[]>(`/explainers${qs}`);
}

export async function retireExplainer(explainerId: number, reason: string): Promise<{ id: number; status: string }> {
  if (await isDemoMode()) {
    const pii = detectClientPii(reason);
    if (pii.length > 0) {
      throw new ApiError(422, { detail: `retire reason contains PII of types [${pii.map((p) => p.kind).join(", ")}]` });
    }
    const ex = demoState.explainers.find((e) => e.id === explainerId);
    if (!ex || ex.status !== "published") {
      throw new ApiError(409, { detail: "only a published explainer can be retired" });
    }
    ex.status = "retired";
    ex.retired_reason = reason;
    return { id: ex.id, status: "retired" };
  }
  return rawFetch<{ id: number; status: string }>(`/explainers/${explainerId}/retire`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

// ---------- Metrics ----------

export async function fetchMetrics(): Promise<MetricsResponse> {
  if (await isDemoMode()) {
    return computeDemoMetrics(demoState.queue, demoState.actions, demoState.runs);
  }
  return rawFetch<MetricsResponse>("/metrics");
}
