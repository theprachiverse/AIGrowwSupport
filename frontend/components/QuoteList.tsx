"use client";

import React from "react";
import type { PulseQuote } from "@/lib/types";

interface QuoteListProps {
  quotes: PulseQuote[];
  onInspectReview: (reviewId: number) => void;
}

/** Verbatim reviews the pulse quotes. Each carries its review id: that id is the citation, and it opens the review. */
export function QuoteList({ quotes, onInspectReview }: QuoteListProps) {
  return (
    <ol className="flex flex-col gap-5">
      {quotes.map((q, i) => (
        <li key={q.review_id} className="flex gap-3.5">
          <span
            className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant pt-1 w-6 shrink-0 tabular-nums"
            aria-hidden="true"
          >
            [{i + 1}]
          </span>
          <blockquote className="flex flex-col gap-1.5 border-l-2 border-light-outline dark:border-dark-outline pl-4">
            <p className="font-body text-[15px] leading-6 text-light-on-surface dark:text-dark-on-surface text-pretty">
              “{q.text || "Verbatim quote unavailable"}”
            </p>
            <footer className="flex flex-wrap items-center gap-x-2 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
              <span>{q.rating != null ? `${q.rating}★` : "Unrated"} Play Store review</span>
              <span aria-hidden="true">·</span>
              <button
                type="button"
                onClick={() => onInspectReview(q.review_id)}
                aria-label={`Citation ${i + 1}: view review RV-${q.review_id}`}
                className="font-mono text-mono-xs rounded text-light-primary dark:text-dark-primary hover:underline underline-offset-2"
              >
                #RV-{q.review_id} ↗
              </button>
            </footer>
          </blockquote>
        </li>
      ))}
    </ol>
  );
}
