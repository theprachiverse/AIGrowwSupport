"use client";

import Link from "next/link";
import React, { useMemo } from "react";
import { Icon, Panel, StatusPill } from "@/components/ui";
import { explainerResolution } from "@/lib/pulse";
import type { RepeatedQuestionSignal, WeeklyRunDetail } from "@/lib/types";

/**
 * Questions that reached the repeat threshold this week, most frequent first.
 *
 * The API reports each cluster as {cluster_id, canonical_text, count} and does not say which explainer answers
 * it, so the explainer and its publish status are shown once, for the run, rather than guessed per question.
 */
export function RepeatedQuestions({
  questions,
  run,
}: {
  questions: RepeatedQuestionSignal[];
  run: Pick<WeeklyRunDetail, "iso_week" | "explainer" | "actions">;
}) {
  const ranked = useMemo(() => [...questions].sort((a, b) => b.count - a.count), [questions]);
  const max = Math.max(1, ...ranked.map((q) => q.count));
  const resolution = explainerResolution(run);

  return (
    <Panel
      ariaLabel="Repeated Support Questions"
      title="Repeated support questions"
      description="Asked 5 or more times this week in the support queue"
      className="lg:col-span-5"
      bodyClassName="flex flex-col"
    >
      {ranked.length === 0 ? (
        <p className="px-5 pb-5 font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
          No single factual question reached 5 occurrences in Week {run.iso_week}.
        </p>
      ) : (
        <ol className="flex flex-col divide-y divide-light-outline dark:divide-dark-outline border-t border-light-outline dark:border-dark-outline">
          {ranked.map((q, i) => (
            <li key={q.cluster_id} className="px-5 py-3.5 flex flex-col gap-2">
              <div className="flex items-start gap-3">
                <span
                  className="font-mono text-mono-sm tabular-nums text-light-on-surface-variant dark:text-dark-on-surface-variant pt-0.5 w-5 shrink-0"
                  aria-hidden="true"
                >
                  {i + 1}
                </span>
                <p className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface text-pretty flex-1">
                  {q.canonical_text}
                </p>
                <span className="font-headline text-headline-md tabular-nums text-light-on-surface dark:text-dark-on-surface shrink-0 leading-snug">
                  {q.count}×
                </span>
              </div>
              <div className="flex items-center gap-3 pl-8">
                <span
                  className="flex-1 h-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-low overflow-hidden"
                  role="img"
                  aria-label={`${q.count} occurrences, ${Math.round((q.count / max) * 100)}% of the most frequent question`}
                >
                  <span
                    className="block h-full rounded-full bg-light-primary dark:bg-dark-primary"
                    style={{ width: `${Math.max(4, (q.count / max) * 100)}%` }}
                  />
                </span>
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant whitespace-nowrap">
                  In this week&apos;s pulse
                </span>
              </div>
            </li>
          ))}
        </ol>
      )}

      <div className="mt-auto px-5 py-3.5 border-t border-light-outline dark:border-dark-outline flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <div className="flex items-center gap-2 min-w-0">
          <Icon name="auto_stories" className="text-title-md text-light-on-surface-variant dark:text-dark-on-surface-variant" />
          {run.explainer ? (
            <Link
              href="/explainers"
              className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface hover:underline truncate"
              title={run.explainer.title}
            >
              {run.explainer.code || `CE-${run.explainer.id}`} · {run.explainer.title}
            </Link>
          ) : (
            <span className="font-label text-label-lg text-light-on-surface-variant dark:text-dark-on-surface-variant">
              No canonical explainer linked
            </span>
          )}
        </div>
        <StatusPill tone={resolution.tone}>{resolution.label}</StatusPill>
      </div>
    </Panel>
  );
}
