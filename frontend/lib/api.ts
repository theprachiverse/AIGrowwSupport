"use client";

import { getSession } from "next-auth/react";
import { demo } from "@/lib/demoBackend";
import { ApiError } from "@/lib/errors";
import type {
  CanonicalExplainer,
  ClaimEvidence,
  EditDraftResponse,
  MeResponse,
  MetricsResponse,
  PendingActionItem,
  QueueItem,
  SourceItem,
  ThemeReviewsResponse,
  UploadReviewsResponse,
  WeeklyRunDetail,
  WeeklyRunSummary,
} from "@/lib/types";

export { ApiError };

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

/** Demo data is opt-in (NEXT_PUBLIC_DEMO_MODE=true). A signed-out visitor is asked to sign in, never shown fake data. */
export const DEMO_MODE = process.env.NEXT_PUBLIC_DEMO_MODE === "true";

/**
 * Local development without Google sign-in (NEXT_PUBLIC_LOCAL_DEV_AUTH=true). No token is sent: the API, running with
 * APP_ENV=dev and LOCAL_DEV_USER set, treats a request from this machine as that user. Unlike demo mode this is the real
 * API and database, and the API refuses the setting in any non-dev environment.
 */
export const LOCAL_DEV_AUTH = process.env.NEXT_PUBLIC_LOCAL_DEV_AUTH === "true";

export function isDemoMode(): boolean {
  return DEMO_MODE;
}

// getSession() is a network call to /api/auth/session; calling it per request doubles every API call.
const SESSION_TTL_MS = 30_000;
let cachedToken: { value: string | undefined; at: number } | null = null;

async function getToken(forceFresh = false): Promise<string | undefined> {
  if (LOCAL_DEV_AUTH) return undefined;
  if (!forceFresh && cachedToken && Date.now() - cachedToken.at < SESSION_TTL_MS) return cachedToken.value;
  const session = await getSession();
  const value = session && !session.error ? session.idToken : undefined;
  cachedToken = { value, at: Date.now() };
  return value;
}

async function send(path: string, init: RequestInit, token: string | undefined): Promise<Response> {
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return fetch(`${API_BASE}${path}`, { ...init, headers });
}

async function rawFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res = await send(path, init, await getToken());
  if (res.status === 401) {
    // The cached token may have just expired: ask the session for a fresh one (NextAuth refreshes it) and retry once.
    const fresh = await getToken(true);
    if (fresh) res = await send(path, init, fresh);
  }
  if (!res.ok) {
    let body: unknown = { detail: res.statusText };
    try {
      body = await res.json();
    } catch {
      // not JSON: keep the status text
    }
    if (res.status === 401) {
      throw new ApiError(401, { detail: "You are not signed in, or the API rejected your session. Sign in again." });
    }
    throw new ApiError(res.status, body);
  }
  return (await res.json()) as T;
}

const qs = (value: string) => encodeURIComponent(value);

// ---------- Identity ----------

export const fetchMe = (): Promise<MeResponse> => (DEMO_MODE ? demo.me() : rawFetch<MeResponse>("/me"));

// ---------- Queue & Questions ----------

export const fetchQueueByStatus = (status: string): Promise<QueueItem[]> =>
  DEMO_MODE ? demo.fetchQueueByStatus(status) : rawFetch<QueueItem[]>(`/queue?status=${qs(status)}`);

export async function fetchAllQueueItems(): Promise<QueueItem[]> {
  if (DEMO_MODE) return demo.fetchAllQueueItems();
  const statuses = ["queued", "ready", "flagged", "approved", "rejected"];
  return (await Promise.all(statuses.map(fetchQueueByStatus))).flat();
}

export const submitQuestion = (text: string): Promise<{ id: number; pii_redacted: boolean }> =>
  DEMO_MODE
    ? demo.submitQuestion(text)
    : rawFetch("/questions", { method: "POST", body: JSON.stringify({ text }) });

export function importQuestionsCsv(file: File): Promise<{ created: number; skipped: number }> {
  if (DEMO_MODE) return demo.importQuestionsCsv(file);
  const form = new FormData();
  form.append("file", file);
  return rawFetch("/questions/import", { method: "POST", body: form });
}

// ---------- Draft Actions ----------

export const editDraft = (draftId: number, body: string): Promise<EditDraftResponse> =>
  DEMO_MODE
    ? demo.editDraft(draftId, body)
    : rawFetch(`/drafts/${draftId}`, { method: "PATCH", body: JSON.stringify({ body }) });

export async function approveDraft(draftId: number): Promise<void> {
  if (DEMO_MODE) return demo.approveDraft(draftId);
  await rawFetch(`/drafts/${draftId}/approve`, { method: "POST" });
}

export async function rejectDraft(draftId: number, reason: string): Promise<void> {
  if (DEMO_MODE) return demo.rejectDraft(draftId, reason);
  await rawFetch(`/drafts/${draftId}/reject`, { method: "POST", body: JSON.stringify({ reason }) });
}

// ---------- Weekly Runs ----------

export const fetchWeeklyRuns = (): Promise<WeeklyRunSummary[]> =>
  DEMO_MODE ? demo.fetchWeeklyRuns() : rawFetch("/weekly-runs");

export const fetchWeeklyRunDetail = (runId: number): Promise<WeeklyRunDetail> =>
  DEMO_MODE ? demo.fetchWeeklyRunDetail(runId) : rawFetch(`/weekly-runs/${runId}`);

export const triggerWeeklyRun = (payload: {
  iso_year?: number;
  iso_week?: number;
  force?: boolean;
}): Promise<{ job_id: number; iso_year: number; iso_week: number }> =>
  DEMO_MODE
    ? demo.triggerWeeklyRun(payload)
    : rawFetch("/weekly-runs", { method: "POST", body: JSON.stringify(payload) });

export function uploadReviewsCsv(file: File): Promise<UploadReviewsResponse> {
  if (DEMO_MODE) return demo.uploadReviewsCsv(file);
  const form = new FormData();
  form.append("file", file);
  return rawFetch("/weekly-runs/upload", { method: "POST", body: form });
}

export const fetchThemeReviews = (themeId: number, limit = 50, offset = 0): Promise<ThemeReviewsResponse> =>
  DEMO_MODE
    ? demo.fetchThemeReviews(themeId)
    : rawFetch(`/themes/${themeId}/reviews?limit=${limit}&offset=${offset}`);

// ---------- Approvals ----------

export const fetchActions = (status: string): Promise<PendingActionItem[]> =>
  DEMO_MODE ? demo.fetchActions(status) : rawFetch(`/actions?status=${qs(status)}`);

export async function fetchAllActions(): Promise<PendingActionItem[]> {
  if (DEMO_MODE) return demo.fetchAllActions();
  const statuses = ["awaiting_approval", "executed", "needs_verification", "rejected"];
  return (await Promise.all(statuses.map(fetchActions))).flat();
}

export const approveAction = (actionId: number, payloadHash: string): Promise<{ id: number; status: string }> =>
  DEMO_MODE
    ? demo.approveAction(actionId, payloadHash)
    : rawFetch(`/actions/${actionId}/approve`, { method: "POST", body: JSON.stringify({ payload_hash: payloadHash }) });

export const sendAction = (draftId: number, payloadHash: string): Promise<{ id: number; status: string; draft_id: number }> =>
  DEMO_MODE
    ? demo.sendAction(draftId, payloadHash)
    : rawFetch(`/actions/${draftId}/send`, { method: "POST", body: JSON.stringify({ payload_hash: payloadHash }) });

export const rejectAction = (actionId: number): Promise<{ id: number; status: string }> =>
  DEMO_MODE ? demo.rejectAction(actionId) : rawFetch(`/actions/${actionId}/reject`, { method: "POST" });

export const markActionVerified = (
  actionId: number,
  outcome: "executed" | "not_executed"
): Promise<{ id: number; status: string }> =>
  DEMO_MODE
    ? demo.markActionVerified(actionId, outcome)
    : rawFetch(`/actions/${actionId}/mark-verified`, { method: "POST", body: JSON.stringify({ outcome }) });

// ---------- Sources & Claims ----------

export const fetchSources = (): Promise<SourceItem[]> => (DEMO_MODE ? demo.fetchSources() : rawFetch("/sources"));

export function fetchClaims(params: { draftId?: number; explainerId?: number }): Promise<ClaimEvidence[]> {
  if (DEMO_MODE) return demo.fetchClaims(params);
  const query = params.draftId != null ? `draft_id=${params.draftId}` : `explainer_id=${params.explainerId ?? ""}`;
  return rawFetch(`/claims?${query}`);
}

// ---------- Canonical Explainers ----------

export const fetchExplainers = (status?: string): Promise<CanonicalExplainer[]> =>
  DEMO_MODE ? demo.fetchExplainers(status) : rawFetch(`/explainers${status ? `?status=${qs(status)}` : ""}`);

export const retireExplainer = (explainerId: number, reason: string): Promise<{ id: number; status: string }> =>
  DEMO_MODE
    ? demo.retireExplainer(explainerId, reason)
    : rawFetch(`/explainers/${explainerId}/retire`, { method: "POST", body: JSON.stringify({ reason }) });

// ---------- Metrics ----------

export const fetchMetrics = (): Promise<MetricsResponse> =>
  DEMO_MODE ? demo.fetchMetrics() : rawFetch("/metrics");
