"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { DraftCard } from "@/components/DraftCard";
import { SourcesDrawer } from "@/components/SourcesDrawer";
import {
  approveDraft,
  editDraft,
  fetchAllQueueItems,
  importQuestionsCsv,
  rejectDraft,
  submitQuestion,
} from "@/lib/api";
import type { QueueFilterStatus, QueueItem } from "@/lib/types";

const STATUS_TABS: { key: QueueFilterStatus; label: string }[] = [
  { key: "all", label: "All" },
  { key: "ready", label: "Ready" },
  { key: "flagged", label: "Flagged" },
  { key: "approved", label: "Approved" },
  { key: "rejected", label: "Rejected" },
];

export default function SupportQueuePage() {
  const [items, setItems] = useState<QueueItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState<QueueFilterStatus>("all");
  const [routeFilter, setRouteFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");

  const [askText, setAskText] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [toast, setToast] = useState<{ kind: "success" | "warning" | "error"; text: string } | null>(
    null
  );

  const [drawerState, setDrawerState] = useState<{
    open: boolean;
    draftId: number | null;
    explainerCode: string | null;
  }>({ open: false, draftId: null, explainerCode: null });

  const csvInputRef = useRef<HTMLInputElement>(null);

  const loadQueue = useCallback(async () => {
    try {
      const data = await fetchAllQueueItems();
      setItems(data);
    } catch (err) {
      setToast({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to load queue",
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadQueue();
  }, [loadQueue]);

  // Poll every 5s while any question is queued/processing
  const hasQueued = useMemo(() => items.some((i) => i.draft === null), [items]);
  useEffect(() => {
    if (!hasQueued) return;
    const id = setInterval(loadQueue, 5000);
    return () => clearInterval(id);
  }, [hasQueued, loadQueue]);

  const kpis = useMemo(() => {
    const pendingReview = items.filter(
      (i) => i.draft === null || i.draft.status === "ready" || i.draft.status === "flagged"
    ).length;
    const draftedCount = items.filter((i) => i.draft !== null).length;
    const canonicalCount = items.filter((i) => i.draft?.route === "CANONICAL_REUSE").length;
    const reuseRate = draftedCount > 0 ? Math.round((canonicalCount / draftedCount) * 100) : 0;
    const flaggedCount = items.filter((i) => i.draft?.status === "flagged").length;
    const piiRedactedCount = items.filter((i) => i.question.pii_redacted).length;
    return { pendingReview, reuseRate, flaggedCount, piiRedactedCount };
  }, [items]);

  const statusCounts = useMemo(() => {
    const map: Record<QueueFilterStatus, number> = {
      all: items.length,
      ready: 0,
      flagged: 0,
      approved: 0,
      rejected: 0,
      queued: 0,
    };
    for (const item of items) {
      const st = (item.draft ? item.draft.status : "queued") as QueueFilterStatus;
      if (st in map) map[st] += 1;
    }
    return map;
  }, [items]);

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return items.filter((item) => {
      const itemStatus = item.draft ? item.draft.status : "queued";
      const matchStatus = statusFilter === "all" || itemStatus === statusFilter;
      const matchRoute =
        routeFilter === "all" ||
        item.draft?.route === routeFilter ||
        (routeFilter === "FALLBACK" && item.draft?.route?.startsWith("FALLBACK"));
      const matchQuery =
        !q ||
        item.question.text.toLowerCase().includes(q) ||
        (item.draft?.body.toLowerCase().includes(q) ?? false) ||
        (item.draft?.explainer_code?.toLowerCase().includes(q) ?? false) ||
        (item.draft?.route.toLowerCase().includes(q) ?? false);
      return matchStatus && matchRoute && matchQuery;
    });
  }, [items, statusFilter, routeFilter, searchQuery]);

  const handleAskSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = askText.trim();
    if (trimmed.length < 3) return;
    setSubmitting(true);
    setToast(null);
    try {
      const res = await submitQuestion(trimmed);
      setAskText("");
      setToast({
        kind: res.pii_redacted ? "warning" : "success",
        text: res.pii_redacted
          ? `Question #${res.id} submitted — PII Firewall masked sensitive identifiers before processing.`
          : `Question #${res.id} submitted to the agentic support pipeline.`,
      });
      await loadQueue();
    } catch (err) {
      setToast({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to submit question",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleCsvUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const res = await importQuestionsCsv(file);
      setToast({
        kind: "success",
        text: `Imported ${res.created} question(s) (${res.skipped} skipped). PII redaction applied at intake.`,
      });
      await loadQueue();
    } catch (err) {
      setToast({
        kind: "error",
        text: err instanceof Error ? err.message : "CSV import failed",
      });
    } finally {
      e.target.value = "";
    }
  };

  return (
    <>
      {/* Top Header Bar */}
      <header className="border-b border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container px-6 lg:px-gutter-xl py-5">
        <div className="max-w-6xl mx-auto flex flex-col gap-5">
          {/* Title + Inline Ask/Test Input Bar */}
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div className="flex flex-col gap-0.5">
              <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
                Support Queue
              </h1>
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Review AI-drafted responses grounded in official AMC, AMFI, SEBI &amp; Groww sources
              </p>
            </div>

            {/* Inline Ask / Test Investor Question Form */}
            <form onSubmit={handleAskSubmit} className="flex items-center gap-2 flex-1 max-w-xl">
              <label htmlFor="ask-question-input" className="sr-only">
                Ask / Test Investor Question
              </label>
              <input
                id="ask-question-input"
                type="text"
                value={askText}
                onChange={(e) => setAskText(e.target.value)}
                placeholder="Ask or test an investor question (e.g., exit load, SIP KYC)..."
                className="flex-1 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface px-3.5 py-2 text-body-sm text-light-on-surface dark:text-dark-on-surface placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:border-light-primary dark:focus:border-dark-primary focus:ring-1 focus:ring-light-primary dark:focus:ring-dark-primary"
              />
              <button
                type="submit"
                disabled={submitting || askText.trim().length < 3}
                className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-lg transition-opacity duration-state-change ease-state-change hover:opacity-90 disabled:opacity-50 shrink-0"
              >
                {submitting ? "Submitting..." : "Submit"}
              </button>
              <input
                ref={csvInputRef}
                type="file"
                accept=".csv,text/csv"
                onChange={handleCsvUpload}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => csvInputRef.current?.click()}
                title="Bulk import questions CSV"
                aria-label="Import questions CSV"
                className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low transition-colors duration-state-change shrink-0"
              >
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                  upload_file
                </span>
                <span className="hidden sm:inline font-label text-label-lg">Import CSV</span>
              </button>
            </form>
          </div>

          {toast && (
            <div
              role="status"
              className={`rounded px-4 py-2.5 flex items-center justify-between gap-3 text-body-sm ${
                toast.kind === "error"
                  ? "border border-light-error/50 dark:border-dark-error/50 bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container"
                  : toast.kind === "warning"
                    ? "border border-light-warning/50 dark:border-dark-warning/50 bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container"
                    : "border border-light-primary/40 dark:border-dark-primary/40 bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container"
              }`}
            >
              <span>{toast.text}</span>
              <button
                type="button"
                onClick={() => setToast(null)}
                aria-label="Dismiss notification"
                className="material-symbols-outlined text-title-md"
              >
                close
              </button>
            </div>
          )}

          {/* Compact KPI Summary Strip */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 items-stretch">
            <article className="h-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface px-4 py-3.5 flex items-center justify-between gap-3">
              <div className="flex flex-col gap-0.5">
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Pending Review
                </span>
                <span className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">
                  {kpis.pendingReview}
                </span>
              </div>
              <div className="w-9 h-9 rounded bg-light-surface-container dark:bg-dark-surface-container border border-light-outline dark:border-dark-outline flex items-center justify-center shrink-0">
                <span
                  className="material-symbols-outlined text-headline-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  aria-hidden="true"
                >
                  pending_actions
                </span>
              </div>
            </article>

            <article className="h-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface px-4 py-3.5 flex items-center justify-between gap-3">
              <div className="flex flex-col gap-0.5">
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Canonical Reuse Rate
                </span>
                <span className="font-headline text-headline-lg text-light-secondary dark:text-dark-secondary tabular-nums">
                  {kpis.reuseRate}%
                </span>
              </div>
              <div className="w-9 h-9 rounded bg-light-secondary-container dark:bg-dark-secondary-container flex items-center justify-center shrink-0">
                <span
                  className="material-symbols-outlined text-headline-md text-light-secondary dark:text-dark-secondary"
                  aria-hidden="true"
                >
                  hub
                </span>
              </div>
            </article>

            <article className="h-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface px-4 py-3.5 flex items-center justify-between gap-3">
              <div className="flex flex-col gap-0.5">
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Flagged for Compliance
                </span>
                <span className="font-headline text-headline-lg text-light-on-error-container dark:text-dark-on-error-container tabular-nums">
                  {kpis.flaggedCount}
                </span>
              </div>
              <div className="w-9 h-9 rounded bg-light-error-container dark:bg-dark-error-container flex items-center justify-center shrink-0">
                <span
                  className="material-symbols-outlined text-headline-md text-light-on-error-container dark:text-dark-on-error-container"
                  aria-hidden="true"
                >
                  gpp_maybe
                </span>
              </div>
            </article>

            <article className="h-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface px-4 py-3.5 flex items-center justify-between gap-3">
              <div className="flex flex-col gap-0.5">
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  PII Redacted
                </span>
                <span className="font-headline text-headline-lg text-light-on-warning-container dark:text-dark-on-warning-container tabular-nums">
                  {kpis.piiRedactedCount}
                </span>
              </div>
              <div className="w-9 h-9 rounded bg-light-warning-container dark:bg-dark-warning-container flex items-center justify-center shrink-0">
                <span
                  className="material-symbols-outlined text-headline-md text-light-on-warning-container dark:text-dark-on-warning-container"
                  aria-hidden="true"
                >
                  shield_lock
                </span>
              </div>
            </article>
          </div>
        </div>
      </header>

      {/* Main Queue Content */}
      <main className="flex-1 px-6 lg:px-gutter-xl py-6">
        <div className="max-w-6xl mx-auto flex flex-col gap-5">
          {/* Filter Toolbar */}
          <section aria-label="Queue filters" className="flex flex-wrap items-center justify-between gap-3">
            {/* Segmented Status Tabs */}
            <div
              role="tablist"
              aria-label="Queue status filter"
              className="inline-flex flex-wrap items-center p-1 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low gap-1"
            >
              {STATUS_TABS.map((tab) => {
                const selected = statusFilter === tab.key;
                const count = statusCounts[tab.key];
                return (
                  <button
                    key={tab.key}
                    role="tab"
                    type="button"
                    aria-selected={selected}
                    onClick={() => setStatusFilter(tab.key)}
                    className={
                      selected
                        ? "px-3 py-1.5 rounded-sm bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface shadow-sm font-label text-label-lg tabular-nums transition-colors duration-state-change ease-state-change"
                        : "px-3 py-1.5 rounded-sm text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-lg tabular-nums transition-colors duration-state-change ease-state-change hover:text-light-on-surface dark:hover:text-dark-on-surface"
                    }
                  >
                    {tab.label}
                    {!loading && (
                      <span className="ml-1.5 text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        {count}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>

            {/* Route Dropdown & Search Box */}
            <div className="flex items-center gap-2.5 flex-1 justify-end min-w-72">
              <label htmlFor="route-filter" className="sr-only">
                Filter by Route
              </label>
              <select
                id="route-filter"
                value={routeFilter}
                onChange={(e) => setRouteFilter(e.target.value)}
                className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container px-3 py-2 text-body-sm text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-1 focus:ring-light-primary dark:focus:ring-dark-primary"
              >
                <option value="all">All Routes</option>
                <option value="FACTUAL_LOOKUP">Factual Lookup</option>
                <option value="CANONICAL_REUSE">Canonical Reuse</option>
                <option value="REFUSE_ADVICE">Refuse Advice</option>
                <option value="FALLBACK">Fallback</option>
              </select>

              <label className="relative flex items-center w-full max-w-xs">
                <span className="sr-only">Search queue</span>
                <span
                  className="material-symbols-outlined absolute left-3 text-title-md text-light-on-surface-variant dark:text-dark-on-surface-variant pointer-events-none"
                  aria-hidden="true"
                >
                  search
                </span>
                <input
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search questions or CE codes..."
                  className="w-full rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container pl-9 pr-3.5 py-2 text-body-sm text-light-on-surface dark:text-dark-on-surface placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:border-light-primary dark:focus:border-dark-primary focus:ring-1 focus:ring-light-primary dark:focus:ring-dark-primary"
                />
              </label>
            </div>
          </section>

          {/* Expandable Question & Draft Queue List */}
          <section aria-label="Investor question queue" className="flex flex-col gap-3">
            {loading && (
              <div className="flex flex-col gap-3" aria-label="Loading support queue">
                {[0, 1, 2].map((idx) => (
                  <div
                    key={idx}
                    className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-5 flex flex-col gap-3 animate-pulse"
                  >
                    <div className="flex items-center gap-2">
                      <div className="h-5 w-32 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-low" />
                      <div className="h-4 w-20 rounded bg-light-surface-container-low dark:bg-dark-surface-container-low" />
                    </div>
                    <div className="h-5 w-3/4 rounded bg-light-surface-container-low dark:bg-dark-surface-container-low" />
                    <div className="h-16 w-full rounded bg-light-surface-container-low dark:bg-dark-surface-container-low" />
                  </div>
                ))}
              </div>
            )}

            {!loading && filteredItems.length === 0 && (
              <div className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-10 text-center flex flex-col items-center gap-2.5">
                <span
                  className="material-symbols-outlined text-display-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  aria-hidden="true"
                >
                  inbox
                </span>
                <p className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
                  No queue items match your current filter
                </p>
                <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Submit a question above or clear your status/route filters.
                </p>
                {(statusFilter !== "all" || routeFilter !== "all" || searchQuery) && (
                  <button
                    type="button"
                    onClick={() => {
                      setStatusFilter("all");
                      setRouteFilter("all");
                      setSearchQuery("");
                    }}
                    className="mt-1 px-3.5 py-1.5 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface font-label text-label-sm hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low"
                  >
                    Clear filters
                  </button>
                )}
              </div>
            )}

            {!loading &&
              filteredItems.map((item, idx) => (
                <DraftCard
                  key={item.question.id}
                  item={item}
                  defaultExpanded={idx === 0}
                  onApprove={async (draftId) => {
                    await approveDraft(draftId);
                    await loadQueue();
                  }}
                  onReject={async (draftId, reason) => {
                    await rejectDraft(draftId, reason);
                    await loadQueue();
                  }}
                  onEdit={async (draftId, newBody) => {
                    await editDraft(draftId, newBody);
                    await loadQueue();
                  }}
                  onInspectSources={(draftId, explainerCode) =>
                    setDrawerState({ open: true, draftId, explainerCode })
                  }
                />
              ))}
          </section>
        </div>
      </main>

      <SourcesDrawer
        open={drawerState.open}
        draftId={drawerState.draftId}
        explainerCode={drawerState.explainerCode}
        onClose={() => setDrawerState({ open: false, draftId: null, explainerCode: null })}
      />
    </>
  );
}
