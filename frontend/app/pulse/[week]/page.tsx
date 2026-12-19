"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ExplainerBrief, RunApproval } from "@/components/RunApproval";
import { PulseDocument } from "@/components/PulseDocument";
import { RepeatedQuestions } from "@/components/RepeatedQuestions";
import { RunStatusBadge } from "@/components/RunStatusBadge";
import { ThemeBarChart } from "@/components/ThemeBarChart";
import { ThemeDrilldown } from "@/components/ThemeDrilldown";
import {
  EmptyState,
  ErrorState,
  Icon,
  Notice,
  PageHeader,
  Skeleton,
  Stat,
  StatStrip,
  buttonClass,
} from "@/components/ui";
import {
  fetchThemeReviews,
  fetchWeeklyRunDetail,
  fetchWeeklyRuns,
  triggerWeeklyRun,
  uploadReviewsCsv,
} from "@/lib/api";
import {
  approvalSummary,
  parseWeekParam,
  defaultPulseWeek,
  repeatedQuestions as getRepeatedQuestions,
  runPeriod,
  weekCode,
} from "@/lib/pulse";
import type {
  ThemeReviewsResponse,
  WeeklyRunDetail,
  WeeklyRunSummary,
  WeeklyTheme,
} from "@/lib/types";

export default function WeeklyPulsePage() {
  const params = useParams<{ week: string }>();
  const router = useRouter();
  const weekParam = params?.week || defaultPulseWeek([]);

  const [runs, setRuns] = useState<WeeklyRunSummary[]>([]);
  const [detail, setDetail] = useState<WeeklyRunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [selectedTheme, setSelectedTheme] = useState<WeeklyTheme | null>(null);
  const [themeReviews, setThemeReviews] = useState<ThemeReviewsResponse | null>(null);
  const [reviewsLoading, setReviewsLoading] = useState(false);
  const [reviewsError, setReviewsError] = useState<string | null>(null);
  const [highlightedReviewId, setHighlightedReviewId] = useState<number | null>(null);

  const [runningLoop, setRunningLoop] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [banner, setBanner] = useState<{ kind: "success" | "warning" | "error"; text: string } | null>(
    null
  );
  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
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
      setLoadError(err instanceof Error ? err.message : "Failed to load weekly pulse");
    } finally {
      setLoading(false);
    }
  }, [weekParam]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const loadThemeReviews = async (theme: WeeklyTheme) => {
    setReviewsLoading(true);
    setReviewsError(null);
    try {
      const res = await fetchThemeReviews(theme.id);
      setThemeReviews(res);
    } catch (err) {
      setThemeReviews(null);
      setReviewsError(err instanceof Error ? err.message : "The reviews could not be loaded.");
    } finally {
      setReviewsLoading(false);
    }
  };

  const handleSelectTheme = async (theme: WeeklyTheme) => {
    setHighlightedReviewId(null);
    setThemeReviews(null);
    setSelectedTheme(theme);
    await loadThemeReviews(theme);
  };

  // A quote carries no theme id, so look for the review in the top themes' traced reviews and open the one that has it.
  const handleInspectReviewById = async (reviewId: number) => {
    const candidates = (detail?.themes ?? []).filter((t) => t.is_top3);
    setReviewsLoading(true);
    try {
      for (const theme of candidates) {
        const res = await fetchThemeReviews(theme.id, 200);
        if (res.reviews.some((r) => r.id === reviewId)) {
          setReviewsError(null);
          setSelectedTheme(theme);
          setThemeReviews(res);
          setHighlightedReviewId(reviewId);
          return;
        }
      }
      setBanner({
        kind: "warning",
        text: `Review #RV-${reviewId} was not found among the top themes' traced reviews.`,
      });
    } catch (err) {
      setBanner({ kind: "error", text: err instanceof Error ? err.message : "Failed to load the review" });
    } finally {
      setReviewsLoading(false);
    }
  };

  const handleUploadCsv = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBanner(null);
    setUploading(true);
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
      setUploading(false);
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

  const repeatedQuestions = useMemo(() => (detail ? getRepeatedQuestions(detail) : []), [detail]);
  const approval = useMemo(() => (detail ? approvalSummary(detail.actions) : null), [detail]);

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
  const shortExcluded = Number(detail?.stats?.short_reviews_excluded);
  const top3Reviews = detail ? detail.themes.filter((t) => t.is_top3).reduce((n, t) => n + t.review_count, 0) : 0;

  return (
    <>
      <PageHeader
        title="Weekly Product Pulse"
        subtitle={
          detail
            ? `Week ${detail.iso_week}, ${detail.iso_year} · ${runPeriod(detail)}${detail.revision > 1 ? ` · Revision ${detail.revision}` : ""}`
            : loading
              ? "Loading reporting period…"
              : "No reporting period"
        }
        status={
          detail && (
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <RunStatusBadge status={detail.status} />
              {approval && approval.total > 0 && (
                <Link
                  href="/approvals"
                  className="font-label text-label-lg rounded text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface hover:underline underline-offset-2"
                >
                  {approval.label}
                </Link>
              )}
            </span>
          )
        }
        actions={
          <>
            {runs.length > 0 && (
              <>
                <label htmlFor="week-selector" className="sr-only">
                  Select ISO week
                </label>
                <select
                  id="week-selector"
                  value={activeWeekCode}
                  onChange={(e) => router.push(`/pulse/${e.target.value}`)}
                  className="rounded border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container py-2 pl-3 pr-9 text-body-sm text-light-on-surface dark:text-dark-on-surface tabular-nums hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low focus:border-light-primary dark:focus:border-dark-primary focus:ring-1 focus:ring-light-primary dark:focus:ring-dark-primary"
                >
                  {runs.map((r) => {
                    const code = weekCode(r.iso_year, r.iso_week);
                    return (
                      <option key={r.id} value={code}>
                        Week {r.iso_week}, {r.iso_year}
                      </option>
                    );
                  })}
                </select>
              </>
            )}

            <input
              ref={fileInputRef}
              type="file"
              accept=".csv,text/csv"
              onChange={handleUploadCsv}
              className="hidden"
              tabIndex={-1}
              aria-hidden="true"
            />
            <button
              type="button"
              disabled={uploading}
              onClick={() => fileInputRef.current?.click()}
              className={buttonClass("secondary")}
            >
              <Icon name="upload_file" />
              {uploading ? "Uploading…" : "Upload Play Store CSV"}
            </button>

            <button
              type="button"
              disabled={runningLoop}
              aria-busy={runningLoop}
              onClick={handleRunWeeklyLoop}
              className={buttonClass("primary")}
            >
              <Icon name="play_arrow" filled />
              {runningLoop ? "Queuing…" : "Run Weekly Loop"}
            </button>
          </>
        }
      />

      <main className="flex-1 px-6 lg:px-gutter-xl py-7">
        <div className="max-w-6xl mx-auto flex flex-col gap-6">
          {banner && (
            <Notice kind={banner.kind} onDismiss={() => setBanner(null)}>
              {banner.text}
            </Notice>
          )}

          {detail?.status === "needs_attention" && detail.attention_reason && (
            <div
              role="alert"
              className="rounded border border-light-error/30 dark:border-dark-error/30 bg-light-error-container dark:bg-dark-error-container px-4 py-3 flex items-start gap-2.5 text-light-on-error-container dark:text-dark-on-error-container text-body-sm"
            >
              <Icon name="warning" filled className="text-title-md shrink-0 mt-px" />
              <span>
                <strong className="font-semibold">Needs attention:</strong> {detail.attention_reason}
              </span>
            </div>
          )}

          {loading && (
            <div className="flex flex-col gap-6" role="status" aria-label="Loading weekly product pulse">
              <Skeleton className="h-[92px] rounded-md" />
              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
                <Skeleton className="lg:col-span-7 h-80 rounded-md" />
                <Skeleton className="lg:col-span-5 h-80 rounded-md" />
              </div>
              <Skeleton className="h-96 rounded-md" />
            </div>
          )}

          {!loading && loadError && (
            <ErrorState title="Couldn't load the weekly pulse" message={loadError} onRetry={loadData} />
          )}

          {!loading && !loadError && !detail && (
            <div className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container shadow-card">
              <EmptyState
                icon="monitoring"
                title="No weekly runs yet"
                message="Upload a Play Store reviews CSV, then run the weekly loop to generate the first pulse."
              />
            </div>
          )}

          {!loading && detail && (
            <>
              <StatStrip label="Week overview">
                <Stat
                  label="Reviews analysed"
                  value={totalReviews.toLocaleString()}
                  hint={
                    Number.isFinite(shortExcluded) && shortExcluded > 0
                      ? `${shortExcluded.toLocaleString()} short reviews excluded`
                      : "Play Store, this week"
                  }
                />
                <Stat
                  label="Themes identified"
                  value={detail.themes.length}
                  hint={
                    totalReviews > 0 && top3Reviews > 0
                      ? `Top 3 cover ${Math.round((top3Reviews / totalReviews) * 100)}% of reviews`
                      : "Ranked by review volume"
                  }
                />
                <Stat
                  label="Recurring questions"
                  value={repeatedQuestions.length}
                  hint="Asked 5+ times in support"
                />
                <Stat
                  label="Pending approvals"
                  value={approval?.awaiting ?? 0}
                  tone={approval && approval.awaiting > 0 ? "warn" : "neutral"}
                  hint={approval && approval.total > 0 ? `of ${approval.total} actions this week` : "No actions yet"}
                  href="/approvals"
                />
              </StatStrip>

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
                <ThemeBarChart
                  themes={detail.themes}
                  selectedThemeId={selectedTheme?.id ?? null}
                  totalReviews={totalReviews}
                  onSelectTheme={handleSelectTheme}
                />
                <RepeatedQuestions questions={repeatedQuestions} run={detail} />
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
                <div className="lg:col-span-8 min-w-0">
                  <PulseDocument run={detail} summary={summaryParagraph} onInspectReview={handleInspectReviewById} />
                </div>
                <div className="lg:col-span-4 flex flex-col gap-6">
                  <RunApproval run={detail} />
                  <ExplainerBrief run={detail} />
                </div>
              </div>
            </>
          )}
        </div>
      </main>

      {selectedTheme && (
        <ThemeDrilldown
          theme={selectedTheme}
          reviews={themeReviews}
          loading={reviewsLoading}
          error={reviewsError}
          highlightedReviewId={highlightedReviewId}
          totalReviews={totalReviews}
          onClose={() => setSelectedTheme(null)}
          onRetry={() => loadThemeReviews(selectedTheme)}
        />
      )}
    </>
  );
}
