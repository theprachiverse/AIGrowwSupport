"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { QuoteList } from "@/components/QuoteList";
import { ThemeBarChart } from "@/components/ThemeBarChart";
import {
  fetchThemeReviews,
  fetchWeeklyRunDetail,
  fetchWeeklyRuns,
  triggerWeeklyRun,
  uploadReviewsCsv,
} from "@/lib/api";
import type {
  RepeatedQuestionSignal,
  ThemeReviewsResponse,
  WeeklyRunDetail,
  WeeklyRunSummary,
  WeeklyTheme,
} from "@/lib/types";

function weekCode(isoYear: number, isoWeek: number): string {
  return `${isoYear}-W${String(isoWeek).padStart(2, "0")}`;
}

function parseWeekParam(param: string): { iso_year: number; iso_week: number } | null {
  const m = /^(\d{4})-W(\d{1,2})$/i.exec(param);
  if (!m) return null;
  return { iso_year: Number(m[1]), iso_week: Number(m[2]) };
}

function extractRepeatedQuestions(run: WeeklyRunDetail): RepeatedQuestionSignal[] {
  if (run.repeated_questions && run.repeated_questions.length > 0) {
    return run.repeated_questions;
  }
  const body = run.pulse?.body ?? "";
  const lines = body.split("\n");
  const out: RepeatedQuestionSignal[] = [];
  let inSection = false;
  let idx = 1;
  for (const line of lines) {
    if (line.toLowerCase().includes("repeated support questions")) {
      inSection = true;
      continue;
    }
    if (inSection) {
      if (!line.trim()) {
        inSection = false;
        continue;
      }
      const m = /"([^"]+)"\s*\((\d+)×\)/.exec(line);
      if (m) {
        out.push({ cluster_id: idx++, canonical_text: m[1], count: Number(m[2]) });
      }
    }
  }
  return out;
}

function formatRunStatus(status: string): string {
  return status
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

export default function WeeklyPulsePage() {
  const params = useParams<{ week: string }>();
  const router = useRouter();
  const weekParam = params?.week || "2026-W49";

  const [runs, setRuns] = useState<WeeklyRunSummary[]>([]);
  const [detail, setDetail] = useState<WeeklyRunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [showRawPulse, setShowRawPulse] = useState(false);

  const [selectedTheme, setSelectedTheme] = useState<WeeklyTheme | null>(null);
  const [themeReviews, setThemeReviews] = useState<ThemeReviewsResponse | null>(null);
  const [reviewsLoading, setReviewsLoading] = useState(false);

  const [runningLoop, setRunningLoop] = useState(false);
  const [banner, setBanner] = useState<{ kind: "success" | "warning" | "error"; text: string } | null>(
    null
  );
  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const list = await fetchWeeklyRuns();
      setRuns(list);
      const parsed = parseWeekParam(weekParam);
      const target =
        (parsed && list.find((r) => r.iso_year === parsed.iso_year && r.iso_week === parsed.iso_week)) ||
        list[0];
      if (target) {
        const d = await fetchWeeklyRunDetail(target.id);
        setDetail(d);
      } else {
        setDetail(null);
      }
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to load weekly pulse",
      });
    } finally {
      setLoading(false);
    }
  }, [weekParam]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleSelectTheme = async (theme: WeeklyTheme) => {
    setSelectedTheme(theme);
    setReviewsLoading(true);
    try {
      const res = await fetchThemeReviews(theme.id);
      setThemeReviews(res);
    } catch {
      setThemeReviews({ total: 0, reviews: [] });
    } finally {
      setReviewsLoading(false);
    }
  };

  const handleInspectReviewById = async (reviewId: number) => {
    const firstTheme = detail?.themes[0];
    if (firstTheme) {
      await handleSelectTheme(firstTheme);
    } else {
      setSelectedTheme({
        id: reviewId,
        label: `Review #RV-${reviewId}`,
        description: null,
        review_count: 1,
        rank: 1,
        is_top3: true,
      });
    }
  };

  const handleUploadCsv = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBanner(null);
    try {
      const res = await uploadReviewsCsv(file);
      setBanner({
        kind: "success",
        text: `Uploaded CSV (${res.rows_total} rows): ${res.rows_kept} kept, ${res.rows_dropped_pii} dropped for PII, ${res.rows_duplicate} duplicates skipped.`,
      });
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Upload failed",
      });
    } finally {
      e.target.value = "";
    }
  };

  const handleRunWeeklyLoop = async () => {
    setRunningLoop(true);
    setBanner(null);
    try {
      const parsed = parseWeekParam(weekParam);
      const res = await triggerWeeklyRun(
        parsed ? { iso_year: parsed.iso_year, iso_week: parsed.iso_week } : {}
      );
      setBanner({
        kind: "success",
        text: `Queued weekly loop job #${res.job_id} for ${weekCode(res.iso_year, res.iso_week)}.`,
      });
    } catch (err) {
      setBanner({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to queue weekly run",
      });
    } finally {
      setRunningLoop(false);
    }
  };

  const repeatedQuestions = useMemo(() => (detail ? extractRepeatedQuestions(detail) : []), [detail]);

  const totalReviews = useMemo(() => {
    if (!detail) return 0;
    const statCount = Number(detail.stats?.reviews_analysed);
    if (!Number.isNaN(statCount) && statCount > 0) return statCount;
    return detail.themes.reduce((acc, t) => acc + t.review_count, 0);
  }, [detail]);

  const summaryParagraph = useMemo(() => {
    if (!detail?.pulse?.body) return "";
    const blocks = detail.pulse.body
      .split(/\n\n+/)
      .map((b) => b.trim())
      .filter(Boolean);
    return blocks[1] || blocks[0] || detail.pulse.body;
  }, [detail]);

  const activeWeekCode = detail ? weekCode(detail.iso_year, detail.iso_week) : weekParam;

  return (
    <>
      {/* Top Header Bar */}
      <header className="border-b border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container px-6 lg:px-gutter-xl py-5">
        <div className="max-w-6xl mx-auto flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
              Weekly Product Pulse
            </h1>
            {detail && (
              <span
                role="status"
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-label text-label-sm ${
                  detail.status === "completed"
                    ? "bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container"
                    : detail.status === "needs_attention" || detail.status === "failed"
                      ? "bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container"
                      : "bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container"
                }`}
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    detail.status === "completed"
                      ? "bg-light-primary dark:bg-dark-primary"
                      : detail.status === "needs_attention" || detail.status === "failed"
                        ? "bg-light-error dark:bg-dark-error"
                        : "bg-light-warning dark:bg-dark-warning"
                  }`}
                  aria-hidden="true"
                />
                <span>{formatRunStatus(detail.status)}</span>
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <label htmlFor="week-selector" className="sr-only">
              Select ISO Week
            </label>
            <select
              id="week-selector"
              value={activeWeekCode}
              onChange={(e) => router.push(`/pulse/${e.target.value}`)}
              className="rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface px-3 py-2 text-body-sm text-light-on-surface dark:text-dark-on-surface tabular-nums focus:border-light-primary dark:focus:border-dark-primary focus:ring-1 focus:ring-light-primary dark:focus:ring-dark-primary"
            >
              {runs.map((r) => {
                const code = weekCode(r.iso_year, r.iso_week);
                const range =
                  typeof r.stats?.date_range === "string" ? ` · ${r.stats.date_range}` : "";
                return (
                  <option key={r.id} value={code}>
                    Week {r.iso_week} ({r.iso_year}){range}
                  </option>
                );
              })}
            </select>

            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,text/csv"
              onChange={handleUploadCsv}
              className="hidden"
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface font-label text-label-lg transition-colors duration-state-change ease-state-change hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low"
            >
              <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                upload_file
              </span>
              <span>Upload Play Store CSV</span>
            </button>

            <button
              type="button"
              disabled={runningLoop}
              onClick={handleRunWeeklyLoop}
              className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-lg transition-colors duration-state-change ease-state-change hover:opacity-90 disabled:opacity-50"
            >
              <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                play_arrow
              </span>
              <span>{runningLoop ? "Queuing..." : "Run Weekly Loop"}</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Bento Content */}
      <main className="flex-1 px-6 lg:px-gutter-xl py-6">
        <div className="max-w-6xl mx-auto flex flex-col gap-5">
          {banner && (
            <div
              role="status"
              className={`rounded px-4 py-3 flex items-center justify-between gap-3 text-body-sm ${
                banner.kind === "error"
                  ? "border border-light-error dark:border-dark-error bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container"
                  : "border border-light-primary dark:border-dark-primary bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container"
              }`}
            >
              <span>{banner.text}</span>
              <button
                type="button"
                onClick={() => setBanner(null)}
                aria-label="Dismiss"
                className="material-symbols-outlined text-title-md"
              >
                close
              </button>
            </div>
          )}

          {detail?.status === "needs_attention" && detail.attention_reason && (
            <div
              role="alert"
              className="rounded border border-light-error dark:border-dark-error bg-light-error-container dark:bg-dark-error-container px-4 py-3 flex items-center gap-3 text-light-on-error-container dark:text-dark-on-error-container text-body-sm"
            >
              <span className="material-symbols-outlined text-headline-md shrink-0" aria-hidden="true">
                warning
              </span>
              <span>
                <strong>Needs Attention:</strong> {detail.attention_reason}
              </span>
            </div>
          )}

          {loading && (
            <div className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-6 font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Loading weekly product pulse...
            </div>
          )}

          {!loading && detail && (
            <>
              {/* Top 2-Column Bento Row (60% / 40%) */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
                <ThemeBarChart
                  themes={detail.themes}
                  selectedThemeId={selectedTheme?.id ?? null}
                  totalReviews={totalReviews}
                  onSelectTheme={handleSelectTheme}
                />

                {/* Right (40% -> 5 cols): Repeated Support Questions */}
                <section
                  aria-label="Repeated Support Questions"
                  className="lg:col-span-5 h-full rounded-md border border-light-secondary dark:border-dark-secondary bg-light-surface-container dark:bg-dark-surface-container p-5 flex flex-col justify-between gap-4"
                >
                  <div className="flex flex-col gap-1">
                    <div className="flex items-center justify-between gap-2">
                      <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                        Repeated Support Questions
                      </h2>
                      <span className="font-mono text-mono-xs px-2 py-0.5 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container tabular-nums">
                        ≥5 this week
                      </span>
                    </div>
                    <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Response Loop → Weekly Loop signal bridge
                    </p>
                  </div>

                  <div className="flex flex-col gap-3 flex-1 justify-center">
                    {repeatedQuestions.length === 0 ? (
                      <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        No single factual question reached ≥5 occurrences in Week {detail.iso_week}.
                      </div>
                    ) : (
                      repeatedQuestions.map((rq) => (
                        <article
                          key={rq.cluster_id}
                          className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 flex flex-col gap-2.5"
                        >
                          <p className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface text-balance">
                            “{rq.canonical_text}”
                          </p>
                          <div className="flex items-center justify-between gap-2">
                            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container font-mono text-mono-xs tabular-nums">
                              <span className="material-symbols-outlined text-body-sm" aria-hidden="true">
                                hub
                              </span>
                              <span>{rq.count}× this week · Surfaced in Pulse</span>
                            </span>
                          </div>
                        </article>
                      ))
                    )}
                  </div>

                  <div className="pt-3 border-t border-light-outline dark:border-dark-outline flex items-center justify-between gap-2">
                    <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Auto-linked to Canonical Explainers
                    </span>
                    <span className="font-mono text-mono-xs text-light-secondary dark:text-dark-secondary tabular-nums">
                      {repeatedQuestions.length} cluster{repeatedQuestions.length === 1 ? "" : "s"} matched
                    </span>
                  </div>
                </section>
              </div>

              {/* Bottom 2-Column Row */}
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
                {/* Left (7 cols): Generated Weekly Pulse Preview */}
                <section
                  aria-label="Generated Weekly Pulse Preview"
                  className="lg:col-span-7 h-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-5 flex flex-col gap-5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-light-outline dark:border-dark-outline">
                    <div className="flex flex-col gap-0.5">
                      <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                        Generated Weekly Pulse Preview
                      </h2>
                      <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Executive one-page digest · Week {detail.iso_week}
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      {detail.pulse && (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-mono text-mono-xs tabular-nums">
                          {detail.pulse.word_count} / 250 words · Validated ✓
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={() => setShowRawPulse((v) => !v)}
                        className="px-2.5 py-1 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-surface-variant dark:text-dark-on-surface-variant font-mono text-mono-xs hover:text-light-on-surface dark:hover:text-dark-on-surface"
                      >
                        {showRawPulse ? "Structured" : "Raw Text"}
                      </button>
                    </div>
                  </div>

                  {detail.pulse ? (
                    showRawPulse ? (
                      <pre className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface whitespace-pre-wrap">
                        {detail.pulse.body}
                      </pre>
                    ) : (
                      <>
                        <p className="font-body text-body-md text-light-on-surface dark:text-dark-on-surface text-pretty">
                          {summaryParagraph}
                        </p>

                        <QuoteList
                          quotes={detail.pulse.quotes}
                          onInspectReview={handleInspectReviewById}
                        />

                        <div className="flex flex-col gap-2 pt-2 border-t border-light-outline dark:border-dark-outline">
                          <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            Recommended Product Action Ideas
                          </span>
                          <ol className="flex flex-col gap-2 text-body-sm font-body text-light-on-surface dark:text-dark-on-surface">
                            {detail.pulse.actions.map((act, i) => (
                              <li key={i} className="flex items-baseline gap-2.5">
                                <span className="font-mono text-mono-xs text-light-on-primary-container dark:text-dark-on-primary-container tabular-nums shrink-0">
                                  {i + 1}.
                                </span>
                                <span>{act}</span>
                              </li>
                            ))}
                          </ol>
                        </div>
                      </>
                    )
                  ) : (
                    <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Pulse has not been generated yet for this run.
                    </p>
                  )}
                </section>

                {/* Right (5 cols): Recurring Confusion & Linked Canonical Explainer */}
                <section
                  aria-label="Recurring Confusion and Linked Canonical Explainer"
                  className="lg:col-span-5 h-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-5 flex flex-col justify-between gap-4"
                >
                  <div className="flex flex-col gap-4">
                    <div className="flex flex-col gap-1 pb-3 border-b border-light-outline dark:border-dark-outline">
                      <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                        Recurring Confusion &amp; Canonical Explainer
                      </h2>
                      <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Top extracted confusion with verified source grounding
                      </p>
                    </div>

                    {detail.confusion && (
                      <div className="flex flex-col gap-2">
                        <span className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
                          {detail.confusion.statement}
                        </span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {detail.confusion.evidence_review_ids.map((rid) => (
                            <span
                              key={rid}
                              className="font-mono text-mono-xs px-2 py-0.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline dark:border-dark-outline text-light-on-surface-variant dark:text-dark-on-surface-variant"
                            >
                              #RV-{rid}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {detail.explainer && (
                      <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 flex flex-col gap-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="px-2.5 py-0.5 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container font-mono text-mono-xs">
                            {detail.explainer.code || `CE-${detail.explainer.id}`}
                          </span>
                          <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                            {detail.explainer.bullets.length} / 6 bullets · Factual only
                          </span>
                        </div>
                        <ul className="flex flex-col gap-2 text-body-sm font-body text-light-on-surface dark:text-dark-on-surface">
                          {detail.explainer.bullets.map((b, idx) => (
                            <li key={idx} className="flex items-start gap-2">
                              <span
                                className="w-1.5 h-1.5 mt-2 rounded-full bg-light-primary dark:bg-dark-primary shrink-0"
                                aria-hidden="true"
                              />
                              <span>{b.text}</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>

                  <div className="pt-3 border-t border-light-outline dark:border-dark-outline flex items-center justify-between gap-3">
                    <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      {detail.status === "completed" ? "All actions executed" : "Ready for sign-off"}
                    </span>
                    <Link
                      href="/approvals"
                      className="shrink-0 inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-lg transition-colors duration-state-change ease-state-change hover:opacity-90"
                    >
                      Review on Approvals Screen →
                    </Link>
                  </div>
                </section>
              </div>
            </>
          )}
        </div>
      </main>

      {/* Theme Traced Reviews Modal */}
      {selectedTheme && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label={`Traced reviews for ${selectedTheme.label}`}
        >
          <div
            className="fixed inset-0 bg-black/40"
            onClick={() => setSelectedTheme(null)}
            aria-hidden="true"
          />
          <div className="relative z-10 w-full max-w-2xl max-h-[80vh] rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container shadow-xl flex flex-col">
            <header className="px-5 py-4 border-b border-light-outline dark:border-dark-outline flex items-center justify-between gap-3">
              <div className="flex flex-col gap-0.5 min-w-0">
                <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface truncate">
                  {selectedTheme.label}
                </h2>
                <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  Traced Play Store Reviews ({themeReviews?.total ?? selectedTheme.review_count} total)
                </span>
              </div>
              <button
                type="button"
                aria-label="Close modal"
                onClick={() => setSelectedTheme(null)}
                className="w-8 h-8 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-surface-variant dark:text-dark-on-surface-variant flex items-center justify-center hover:text-light-on-surface dark:hover:text-dark-on-surface"
              >
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                  close
                </span>
              </button>
            </header>

            <div className="p-5 overflow-y-auto flex flex-col gap-3">
              {reviewsLoading && (
                <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Loading traced reviews...
                </p>
              )}
              {!reviewsLoading &&
                themeReviews?.reviews.map((rev) => (
                  <article
                    key={rev.id}
                    className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 flex flex-col gap-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded-full bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container font-label text-label-sm tabular-nums">
                          {rev.rating ?? "—"}★
                        </span>
                        <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          #RV-{rev.id}
                        </span>
                        <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                          {rev.date}
                        </span>
                      </div>
                      <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                        dist {rev.distance.toFixed(3)}
                      </span>
                    </div>
                    <p className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">
                      “{rev.text}”
                    </p>
                  </article>
                ))}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
