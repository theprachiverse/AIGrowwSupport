"use client";

import React, { useState } from "react";
import { QuoteList } from "@/components/QuoteList";
import { StatusPill, buttonClass, cx } from "@/components/ui";
import { runPeriod } from "@/lib/pulse";
import type { WeeklyRunDetail } from "@/lib/types";

function SectionHeading({ children }: { children: React.ReactNode }) {
  return (
    <h3 className="font-label text-label-sm uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant pb-2 mb-4 border-b border-light-outline dark:border-dark-outline">
      {children}
    </h3>
  );
}

/**
 * The generated pulse, set as a document. Everything shown comes from the run: the themes, confusion, quotes
 * and actions the pulse was built from. The raw generated text stays one toggle away.
 */
export function PulseDocument({
  run,
  summary,
  onInspectReview,
}: {
  run: WeeklyRunDetail;
  summary: string;
  onInspectReview: (reviewId: number) => void;
}) {
  const [raw, setRaw] = useState(false);
  const pulse = run.pulse;
  const topThemes = run.themes.filter((t) => t.is_top3).sort((a, b) => a.rank - b.rank);

  return (
    <article
      aria-label="Generated Weekly Pulse"
      className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container shadow-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 px-6 sm:px-10 pt-5">
        <span className="font-label text-label-sm uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
          Generated pulse · Revision {run.revision}
        </span>
        {pulse && (
          <div className="flex items-center gap-2">
            <StatusPill tone={pulse.status === "validated" ? "ok" : "neutral"}>
              {pulse.status === "validated" ? "Validated" : pulse.status.replace(/_/g, " ")}
            </StatusPill>
            <button
              type="button"
              aria-pressed={raw}
              onClick={() => setRaw((v) => !v)}
              className={buttonClass("ghost", "sm", "font-mono !text-mono-xs")}
            >
              {raw ? "Formatted view" : "Raw text"}
            </button>
          </div>
        )}
      </div>

      {!pulse ? (
        <p className="px-6 sm:px-10 py-10 font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
          The pulse has not been generated yet for this run.
        </p>
      ) : raw ? (
        <pre className="mx-6 sm:mx-10 my-6 rounded bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface whitespace-pre-wrap break-words">
          {pulse.body}
        </pre>
      ) : (
        <div className="px-6 sm:px-10 pt-4 pb-10 max-w-[46rem] flex flex-col gap-9">
          <header className="flex flex-col gap-3">
            <h2 className="font-display text-display-md text-light-on-surface dark:text-dark-on-surface text-balance">
              Week {run.iso_week} Product Pulse
            </h2>
            <p className="font-label text-label-lg text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
              {runPeriod(run)} · {pulse.word_count} / 250 words
            </p>
            {summary && (
              <p className="font-body text-[17px] leading-8 text-light-on-surface dark:text-dark-on-surface text-pretty pt-1">
                {summary}
              </p>
            )}
          </header>

          {topThemes.length > 0 && (
            <section aria-label="Top themes">
              <SectionHeading>Top themes</SectionHeading>
              <ol className="flex flex-col gap-3">
                {topThemes.map((t) => (
                  <li key={t.id} className="flex items-baseline gap-3.5">
                    <span className="font-mono text-mono-sm text-light-primary dark:text-dark-primary tabular-nums w-6 shrink-0">
                      {String(t.rank).padStart(2, "0")}
                    </span>
                    <div className="flex-1 min-w-0">
                      <p className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">{t.label}</p>
                      {t.description && (
                        <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant text-pretty">
                          {t.description}
                        </p>
                      )}
                    </div>
                    <span className="font-mono text-mono-sm tabular-nums text-light-on-surface dark:text-dark-on-surface shrink-0">
                      {t.review_count}
                    </span>
                  </li>
                ))}
              </ol>
            </section>
          )}

          {run.confusion && (
            <section aria-label="Recurring confusion">
              <SectionHeading>Recurring confusion</SectionHeading>
              <p className="font-title text-[17px] leading-7 text-light-on-surface dark:text-dark-on-surface text-pretty">
                {run.confusion.statement}
              </p>
              {run.confusion.evidence_review_ids.length > 0 && (
                <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Evidence
                  {run.confusion.evidence_review_ids.map((rid) => (
                    <button
                      key={rid}
                      type="button"
                      onClick={() => onInspectReview(rid)}
                      aria-label={`View evidence review RV-${rid}`}
                      className="font-mono text-mono-xs rounded text-light-primary dark:text-dark-primary hover:underline underline-offset-2"
                    >
                      #RV-{rid}
                    </button>
                  ))}
                </p>
              )}
            </section>
          )}

          {pulse.quotes.length > 0 && (
            <section aria-label="What users said">
              <SectionHeading>What users said</SectionHeading>
              <QuoteList quotes={pulse.quotes} onInspectReview={onInspectReview} />
            </section>
          )}

          {pulse.actions.length > 0 && (
            <section aria-label="Recommended product actions">
              <SectionHeading>Recommended actions</SectionHeading>
              <ol className="flex flex-col gap-3">
                {pulse.actions.map((act, i) => (
                  <li key={i} className="flex items-baseline gap-3.5">
                    <span
                      className={cx(
                        "font-mono text-mono-sm tabular-nums w-6 shrink-0",
                        "text-light-primary dark:text-dark-primary"
                      )}
                    >
                      {i + 1}.
                    </span>
                    <span className="font-body text-body-md text-light-on-surface dark:text-dark-on-surface text-pretty">{act}</span>
                  </li>
                ))}
              </ol>
            </section>
          )}
        </div>
      )}
    </article>
  );
}
