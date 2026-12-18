"use client";

import React, { useEffect, useMemo, useRef } from "react";
import { ErrorState, Icon, Skeleton, StatusPill, buttonClass, cx } from "@/components/ui";
import type { ThemeReviewsResponse, WeeklyTheme } from "@/lib/types";

interface ThemeDrilldownProps {
  theme: WeeklyTheme;
  reviews: ThemeReviewsResponse | null;
  loading: boolean;
  error: string | null;
  highlightedReviewId: number | null;
  totalReviews: number;
  onClose: () => void;
  onRetry: () => void;
}

const FOCUSABLE = 'a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])';

/** Slide-over listing the Play Store reviews a theme was built from. Esc closes; focus is trapped and restored. */
export function ThemeDrilldown({
  theme,
  reviews,
  loading,
  error,
  highlightedReviewId,
  totalReviews,
  onClose,
  onRetry,
}: ThemeDrilldownProps) {
  const panelRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const highlightedRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const previouslyFocused = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevOverflow;
      previouslyFocused?.focus?.();
    };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
        return;
      }
      if (e.key !== "Tab" || !panelRef.current) return;
      const items = Array.from(panelRef.current.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  useEffect(() => {
    if (highlightedReviewId != null && reviews) highlightedRef.current?.scrollIntoView({ block: "center" });
  }, [highlightedReviewId, reviews]);

  const mix = useMemo(() => {
    const loaded = reviews?.reviews ?? [];
    const rated = loaded.filter((r) => r.rating != null);
    const counts = [5, 4, 3, 2, 1].map((star) => ({ star, n: rated.filter((r) => r.rating === star).length }));
    const avg = rated.length ? rated.reduce((acc, r) => acc + (r.rating ?? 0), 0) / rated.length : null;
    return { counts, max: Math.max(1, ...counts.map((c) => c.n)), avg, loaded: loaded.length };
  }, [reviews]);

  const total = reviews?.total ?? theme.review_count;
  const share = totalReviews > 0 ? Math.round((theme.review_count / totalReviews) * 100) : null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-labelledby="drilldown-title">
      <div className="fixed inset-0 bg-black/40" onClick={onClose} aria-hidden="true" />
      <div
        ref={panelRef}
        className="relative z-10 w-full max-w-xl h-full bg-light-surface-container dark:bg-dark-surface-container border-l border-light-outline dark:border-dark-outline shadow-xl flex flex-col animate-drawer-in"
      >
        <header className="px-6 pt-5 pb-4 border-b border-light-outline dark:border-dark-outline flex items-start justify-between gap-4">
          <div className="flex flex-col gap-2 min-w-0">
            <div className="flex items-center gap-2">
              <StatusPill tone={theme.is_top3 ? "ok" : "neutral"} dot={false}>
                {theme.is_top3 ? `Top theme #${theme.rank}` : `Rank #${theme.rank}`}
              </StatusPill>
              <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                {theme.review_count} reviews{share !== null ? ` · ${share}% of analysed` : ""}
              </span>
            </div>
            <h2 id="drilldown-title" className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface text-balance">
              {theme.label}
            </h2>
            {theme.description && (
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
                {theme.description}
              </p>
            )}
          </div>
          <button
            ref={closeRef}
            type="button"
            aria-label="Close traced reviews"
            onClick={onClose}
            className={buttonClass("ghost", "sm", "shrink-0 !px-1.5")}
          >
            <Icon name="close" className="text-headline-md" />
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-6 py-5 flex flex-col gap-6">
          {!loading && !error && mix.loaded > 0 && (
            <section aria-label="Rating mix" className="flex flex-col gap-2.5">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="font-label text-label-sm uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Rating mix
                </h3>
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {mix.avg !== null ? `${mix.avg.toFixed(1)}★ average · ` : ""}
                  {mix.loaded} of {total} loaded
                </span>
              </div>
              <ul className="flex flex-col gap-1">
                {mix.counts.map(({ star, n }) => (
                  <li key={star} className="grid grid-cols-[2rem_1fr_2rem] items-center gap-2">
                    <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">{star}★</span>
                    <span className="h-1.5 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-low overflow-hidden">
                      <span
                        className="block h-full rounded-full bg-light-on-surface-variant/60 dark:bg-dark-on-surface-variant/60"
                        style={{ width: `${(n / mix.max) * 100}%` }}
                      />
                    </span>
                    <span className="font-mono text-mono-xs text-right tabular-nums text-light-on-surface dark:text-dark-on-surface">{n}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section aria-label="Traced reviews" className="flex flex-col gap-1">
            <h3 className="font-label text-label-sm uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant pb-1">
              Traced Play Store reviews
            </h3>

            {loading && (
              <div className="flex flex-col gap-4" role="status" aria-label="Loading traced reviews">
                {[0, 1, 2].map((i) => (
                  <div key={i} className="flex flex-col gap-2">
                    <Skeleton className="h-3 w-28" />
                    <Skeleton className="h-4 w-full" />
                    <Skeleton className="h-4 w-4/5" />
                  </div>
                ))}
              </div>
            )}

            {!loading && error && <ErrorState title="Couldn't load the traced reviews" message={error} onRetry={onRetry} />}

            {!loading && !error && reviews && reviews.reviews.length === 0 && (
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant py-4">
                No reviews are traced to this theme.
              </p>
            )}

            {!loading && !error && (
              <ul className="flex flex-col divide-y divide-light-outline dark:divide-dark-outline">
                {reviews?.reviews.map((rev) => {
                  const highlighted = rev.id === highlightedReviewId;
                  return (
                    <li
                      key={rev.id}
                      ref={
                        highlighted
                          ? (el) => {
                              highlightedRef.current = el;
                            }
                          : undefined
                      }
                      aria-current={highlighted ? "true" : undefined}
                      className={cx(
                        "py-4 flex flex-col gap-1.5",
                        highlighted && "-mx-3 px-3 rounded bg-light-primary-container dark:bg-dark-primary-container"
                      )}
                    >
                      <div className="flex items-center justify-between gap-2 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        <span className="flex items-center gap-2 tabular-nums">
                          <span className="text-light-on-surface dark:text-dark-on-surface">{rev.rating ?? "—"}★</span>
                          <span className="font-mono text-mono-xs">#RV-{rev.id}</span>
                          <span>{rev.date}</span>
                        </span>
                        <span className="font-mono text-mono-xs tabular-nums" title="Embedding distance to the theme centre (lower is closer)">
                          dist {rev.distance.toFixed(3)}
                        </span>
                      </div>
                      <p className="font-body text-body-md text-light-on-surface dark:text-dark-on-surface text-pretty">{rev.text}</p>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
