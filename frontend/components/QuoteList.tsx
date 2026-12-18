"use client";

import React from "react";
import type { PulseQuote } from "@/lib/types";

interface QuoteListProps {
  quotes: PulseQuote[];
  onInspectReview: (reviewId: number) => void;
}

export function QuoteList({ quotes, onInspectReview }: QuoteListProps) {
  return (
    <div className="flex flex-col gap-2.5">
      <span className="font-label text-label-sm uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
        Traced Play Store Evidence
      </span>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-stretch">
        {quotes.map((q) => {
          const isOneStar = (q.rating ?? 2) <= 1;
          return (
            <article
              key={q.review_id}
              className="h-full rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-3.5 flex flex-col justify-between gap-2.5"
            >
              <div className="flex items-center justify-between gap-2">
                <span
                  className={`px-2 py-0.5 rounded-full font-label text-label-sm tabular-nums ${
                    isOneStar
                      ? "bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container"
                      : "bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container"
                  }`}
                >
                  {q.rating ?? 2}★
                </span>
                <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  #RV-{q.review_id}
                </span>
              </div>
              <p className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface text-pretty">
                “{q.text || "Verbatim quote unavailable"}”
              </p>
              <button
                type="button"
                onClick={() => onInspectReview(q.review_id)}
                className="self-start font-label text-label-sm text-light-on-primary-container dark:text-dark-on-primary-container hover:underline"
              >
                View review ↗
              </button>
            </article>
          );
        })}
      </div>
    </div>
  );
}
