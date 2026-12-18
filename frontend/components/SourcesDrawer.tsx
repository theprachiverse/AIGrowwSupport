"use client";

import React, { useEffect, useState } from "react";
import { fetchClaims } from "@/lib/api";
import { formatShortDate, formatUrlHost } from "@/lib/pii";
import type { ClaimEvidence } from "@/lib/types";

interface SourcesDrawerProps {
  open: boolean;
  onClose: () => void;
  draftId?: number | null;
  explainerId?: number | null;
  title?: string;
  explainerCode?: string | null;
}

function highlightNumbers(text: string): React.ReactNode[] {
  const parts = text.split(/(\b\d+(?:\.\d+)?%|\b\d+\s+(?:year|years|days|months)\b|₹[\d,]+(?:\.\d+)?)/gi);
  return parts.map((part, idx) => {
    if (
      /^(\d+(?:\.\d+)?%|\d+\s+(?:year|years|days|months)|₹[\d,]+(?:\.\d+)?)$/i.test(part)
    ) {
      return (
        <span
          key={idx}
          className="px-1.5 py-0.5 rounded-sm bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-mono text-mono-xs"
        >
          {part}
        </span>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export function SourcesDrawer({
  open,
  onClose,
  draftId,
  explainerId,
  title,
  explainerCode,
}: SourcesDrawerProps) {
  const [claims, setClaims] = useState<ClaimEvidence[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || (draftId == null && explainerId == null)) return;
    let active = true;
    setLoading(true);
    setError(null);
    fetchClaims({
      draftId: draftId ?? undefined,
      explainerId: explainerId ?? undefined,
    })
      .then((data) => {
        if (active) setClaims(data);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load claims");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, draftId, explainerId]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const headerLabel =
    title ||
    (draftId != null
      ? `Evidence for Draft #${draftId}`
      : explainerId != null
        ? `Evidence for Explainer #${explainerId}`
        : "Source & Trace Inspector");

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label={headerLabel}>
      <div className="fixed inset-0 bg-black/40 backdrop-blur-[1px]" onClick={onClose} aria-hidden="true" />
      <aside className="relative z-10 w-full max-w-md h-full border-l border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container shadow-xl flex flex-col justify-between animate-drawer-in">
        <div className="p-6 flex flex-col gap-5 overflow-y-auto">
          {/* Header */}
          <div className="flex items-center justify-between gap-3 pb-4 border-b border-light-outline dark:border-dark-outline">
            <div className="flex items-center gap-2 min-w-0">
              <span
                className="material-symbols-outlined text-headline-md text-light-primary dark:text-dark-primary shrink-0"
                aria-hidden="true"
              >
                fact_check
              </span>
              <div className="flex flex-col min-w-0">
                <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface truncate">
                  {headerLabel}
                </h2>
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Claim Provenance Inspector
                </span>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close drawer"
              className="w-8 h-8 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-surface-variant dark:text-dark-on-surface-variant flex items-center justify-center hover:text-light-on-surface dark:hover:text-dark-on-surface shrink-0"
            >
              <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                close
              </span>
            </button>
          </div>

          {loading && (
            <div className="p-4 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Loading claim provenance from allowlisted corpus...
            </div>
          )}

          {error && (
            <div className="p-4 rounded border border-light-error/50 dark:border-dark-error/50 bg-light-error-container dark:bg-dark-error-container font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container">
              {error}
            </div>
          )}

          {!loading && !error && claims.length === 0 && (
            <div className="p-4 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              No individual chunk claims attached to this draft (e.g. deterministic compliance refusal or template response).
            </div>
          )}

          {!loading &&
            claims.map((claim) => (
              <div key={claim.id} className="flex flex-col gap-4">
                {/* Claim Block */}
                <div className="rounded border border-light-secondary/40 dark:border-dark-secondary/40 bg-light-secondary-container dark:bg-dark-secondary-container p-4 flex flex-col gap-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-label text-label-sm text-light-on-secondary-container dark:text-dark-on-secondary-container">
                      Claim Being Verified
                    </span>
                    {explainerCode && (
                      <span className="font-mono text-mono-xs px-2 py-0.5 rounded-sm bg-light-surface-container dark:bg-dark-surface-container text-light-on-secondary-container dark:text-dark-on-secondary-container">
                        {explainerCode}
                      </span>
                    )}
                  </div>
                  <p className="font-body text-body-md text-light-on-secondary-container dark:text-dark-on-secondary-container text-pretty">
                    “{claim.text}”
                  </p>
                </div>

                {/* Retrieved Chunk Card */}
                <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 flex flex-col gap-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-mono-xs px-2 py-0.5 rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline dark:border-dark-outline text-light-on-surface dark:text-dark-on-surface">
                      {claim.chunk_id}
                    </span>
                    {claim.section && (
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        {claim.section}
                      </span>
                    )}
                  </div>
                  <p className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface leading-relaxed text-pretty">
                    “{claim.chunk_text ? highlightNumbers(claim.chunk_text) : "Chunk excerpt unavailable"}”
                  </p>
                </div>

                {/* Source Metadata Card */}
                <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface p-4 flex flex-col gap-3">
                  <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Source Metadata
                  </span>
                  <dl className="flex flex-col gap-2 text-body-sm">
                    <div className="flex items-center justify-between gap-2">
                      <dt className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Document
                      </dt>
                      <dd className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface text-right">
                        {claim.source_title || "Official Source"}
                      </dd>
                    </div>
                    {claim.publisher && (
                      <div className="flex items-center justify-between gap-2">
                        <dt className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Publisher
                        </dt>
                        <dd className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
                          {claim.publisher}
                        </dd>
                      </div>
                    )}
                    {claim.source_url && (
                      <div className="flex items-center justify-between gap-2">
                        <dt className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant shrink-0">
                          Exact URL
                        </dt>
                        <dd className="min-w-0 truncate">
                          <a
                            href={claim.source_url}
                            target="_blank"
                            rel="noreferrer"
                            className="font-mono text-mono-xs text-light-on-primary-container dark:text-dark-on-primary-container hover:underline"
                          >
                            {formatUrlHost(claim.source_url)} ↗
                          </a>
                        </dd>
                      </div>
                    )}
                    {claim.as_of && (
                      <div className="flex items-center justify-between gap-2">
                        <dt className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Fact As-Of Date
                        </dt>
                        <dd className="font-mono text-mono-xs text-light-on-surface dark:text-dark-on-surface tabular-nums">
                          {formatShortDate(claim.as_of)}
                        </dd>
                      </div>
                    )}
                    {claim.content_hash && (
                      <div className="flex items-center justify-between gap-2">
                        <dt className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Content Hash
                        </dt>
                        <dd className="font-mono text-mono-xs text-light-on-surface dark:text-dark-on-surface tabular-nums">
                          {claim.content_hash}
                        </dd>
                      </div>
                    )}
                    <div className="flex items-center justify-between gap-2 pt-2 border-t border-light-outline dark:border-dark-outline">
                      <dt className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
                        Last Checked
                      </dt>
                      <dd className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {claim.last_checked_at || claim.as_of ? formatShortDate((claim.last_checked_at || claim.as_of) as string) : "Not recorded"}
                      </dd>
                    </div>
                  </dl>
                </div>
              </div>
            ))}
        </div>

        <div className="p-4 border-t border-light-outline dark:border-dark-outline flex items-center justify-between gap-2">
          <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {claims.length > 0 ? `${claims.length} verified claim(s)` : "Allowlist verified"}
          </span>
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-lg hover:opacity-90 transition-opacity duration-state-change"
          >
            Done
          </button>
        </div>
      </aside>
    </div>
  );
}
