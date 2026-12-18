"use client";

import Link from "next/link";
import React, { useState } from "react";
import { ApiError } from "@/lib/api";
import { formatShortDate, formatUrlHost } from "@/lib/pii";
import type { CanonicalExplainer } from "@/lib/types";

interface ExplainerCardProps {
  explainer: CanonicalExplainer;
  highlighted?: boolean;
  onRetire: (explainerId: number, reason: string) => Promise<void>;
  onInspectSources: (explainerId: number, code: string | null) => void;
  /** False for the `support` role: retiring is approver-only on the API. */
  canRetire?: boolean;
}

export function ExplainerCard({
  explainer,
  highlighted = false,
  onRetire,
  onInspectSources,
  canRetire = true,
}: ExplainerCardProps) {
  const [retiring, setRetiring] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleRetireSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reason.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await onRetire(explainer.id, reason.trim());
      setRetiring(false);
      setReason("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to retire explainer");
    } finally {
      setBusy(false);
    }
  };

  if (explainer.status === "retired") {
    return (
      <article className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 flex flex-wrap items-center justify-between gap-3 opacity-90">
        <div className="flex flex-wrap items-center gap-3 min-w-0">
          <span className="font-mono text-mono-xs px-2.5 py-1 rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline dark:border-dark-outline text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {explainer.code || `CE-${explainer.id}`}
          </span>
          <span className="font-title text-title-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {explainer.title}
          </span>
        </div>
        <span
          role="status"
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container font-label text-label-sm tabular-nums shrink-0"
        >
          <span className="material-symbols-outlined text-body-sm" aria-hidden="true">
            history
          </span>
          <span>{explainer.retired_reason || "Retired by approver"}</span>
        </span>
      </article>
    );
  }

  return (
    <article
      className={`rounded-md border bg-light-surface-container dark:bg-dark-surface-container shadow-card p-5 flex flex-col gap-4 ${
        highlighted
          ? "border-light-secondary/50 dark:border-dark-secondary/50"
          : "border-light-outline dark:border-dark-outline"
      }`}
    >
      {/* Top Row */}
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-mono-xs px-2.5 py-1 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline dark:border-dark-outline text-light-on-surface dark:text-dark-on-surface">
            {explainer.code || `CE-${explainer.id}`}
          </span>

          {explainer.status === "published" ? (
            <span
              role="status"
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-label text-label-sm"
            >
              <span className="w-1.5 h-1.5 rounded-full bg-light-primary dark:bg-dark-primary" aria-hidden="true" />
              Published · Active in RAG
            </span>
          ) : explainer.status === "pending_approval" ? (
            <span
              role="status"
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container font-label text-label-sm"
            >
              <span className="w-1.5 h-1.5 rounded-full bg-light-warning dark:bg-dark-warning" aria-hidden="true" />
              Pending Approval
            </span>
          ) : (
            <span
              role="status"
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-low text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm"
            >
              {explainer.status}
            </span>
          )}

          <span
            role="status"
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container font-mono text-mono-xs tabular-nums"
          >
            <span className="material-symbols-outlined text-body-sm" aria-hidden="true">
              hub
            </span>
            <span>Reused {explainer.times_reused} times · 0 corpus calls</span>
          </span>
        </div>

        <div className="flex items-center gap-2.5 shrink-0">
          {explainer.published_at && (
            <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
              Published {formatShortDate(explainer.published_at)}
            </span>
          )}
          <button
            type="button"
            onClick={() => onInspectSources(explainer.id, explainer.code)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface font-label text-label-sm hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low transition-colors duration-state-change"
          >
            <span className="material-symbols-outlined text-body-sm text-light-primary dark:text-dark-primary" aria-hidden="true">
              fact_check
            </span>
            Claims
          </button>
          {explainer.status === "published" && canRetire && (
            <button
              type="button"
              onClick={() => setRetiring((v) => !v)}
              className="px-3 py-1.5 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm hover:text-light-on-surface dark:hover:text-dark-on-surface hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low transition-colors duration-state-change ease-state-change"
            >
              Retire
            </button>
          )}
        </div>
      </header>

      {/* Title */}
      <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
        {explainer.title}
      </h2>

      {/* Retire Form */}
      {retiring && (
        <form
          onSubmit={handleRetireSubmit}
          className="rounded border border-light-warning/50 dark:border-dark-warning/50 bg-light-warning-container dark:bg-dark-warning-container p-3.5 flex flex-wrap items-center gap-2.5"
        >
          <label htmlFor={`retire-${explainer.id}`} className="sr-only">
            Retirement reason
          </label>
          <input
            id={`retire-${explainer.id}`}
            type="text"
            required
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Reason for retiring this explainer (no PII)..."
            className="flex-1 min-w-60 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container px-3 py-1.5 text-body-sm text-light-on-surface dark:text-dark-on-surface"
          />
          <button
            type="button"
            onClick={() => setRetiring(false)}
            className="px-3 py-1.5 rounded bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface font-label text-label-sm"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy || !reason.trim()}
            className="px-3.5 py-1.5 rounded bg-light-error text-white font-label text-label-sm hover:opacity-90 disabled:opacity-50"
          >
            {busy ? "Retiring..." : "Confirm Retire"}
          </button>
          {error && (
            <p className="w-full text-body-sm text-light-on-error-container dark:text-dark-on-error-container">
              {error}
            </p>
          )}
        </form>
      )}

      {/* Bullets List */}
      <ul className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 flex flex-col gap-2.5">
        {explainer.bullets.map((b, idx) => (
          <li key={idx} className="flex items-start gap-2.5">
            <span
              className="w-1.5 h-1.5 mt-2 rounded-full bg-light-primary dark:bg-dark-primary shrink-0"
              aria-hidden="true"
            />
            <span className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">
              {b.text}{" "}
              {(b.source_label || b.source_id) && (
                <span className="font-mono text-mono-xs px-1.5 py-0.5 rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline dark:border-dark-outline text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  [{b.source_label || b.source_id}]
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>

      {/* Official Source Links Row */}
      <div className="flex flex-wrap items-center gap-2">
        {explainer.links.map((url) => (
          <a
            key={url}
            href={url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-sm border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-primary-container dark:text-dark-on-primary-container font-mono text-mono-xs hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors duration-state-change ease-state-change"
          >
            <span className="material-symbols-outlined text-body-sm text-light-primary dark:text-dark-primary" aria-hidden="true">
              verified
            </span>
            <span>{formatUrlHost(url)} ↗</span>
          </a>
        ))}
      </div>

      {/* Bottom Recently Reused By Strip */}
      {explainer.recent_usages && explainer.recent_usages.length > 0 && (
        <footer className="pt-3 border-t border-light-outline dark:border-dark-outline flex flex-col gap-2">
          <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Recently Reused By (links to /queue)
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {explainer.recent_usages.map((u) => (
              <Link
                key={u.question_id}
                href="/queue"
                className="px-2.5 py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline dark:border-dark-outline text-light-on-surface dark:text-dark-on-surface font-mono text-mono-xs hover:border-light-secondary dark:hover:border-dark-secondary tabular-nums transition-colors duration-state-change"
              >
                “{u.question_text}” · sim {u.similarity.toFixed(2)}
              </Link>
            ))}
          </div>
        </footer>
      )}
    </article>
  );
}
