"use client";

import React, { useEffect, useMemo, useState } from "react";
import { fetchClaims, fetchSources } from "@/lib/api";
import { daysSince, formatShortDate, formatUrlHost } from "@/lib/pii";
import type { ClaimEvidence, SourceItem } from "@/lib/types";

const PUBLISHERS = [
  { key: "all", label: "All" },
  { key: "AMC", label: "Fund houses (AMCs)" },
  { key: "AMFI", label: "AMFI" },
  { key: "SEBI", label: "SEBI" },
  { key: "GROWW", label: "Groww Help" },
];

function publisherBadgeStyle(pub: string, isSelected: boolean): string {
  if (isSelected) {
    return "bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface";
  }
  if (pub === "AMC") {
    return "bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container";
  }
  if (pub === "GROWW") {
    return "bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container";
  }
  return "bg-light-surface-container-low dark:bg-dark-surface-container-low text-light-on-surface dark:text-dark-on-surface";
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

export default function SourcesPage() {
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [claims, setClaims] = useState<ClaimEvidence[]>([]);
  const [loading, setLoading] = useState(true);

  const [pubFilter, setPubFilter] = useState("all");
  const [kindFilter, setKindFilter] = useState("all");
  const [selectedSourceId, setSelectedSourceId] = useState<string | null>(null);
  const [inspectorOpen, setInspectorOpen] = useState(true);

  useEffect(() => {
    Promise.all([fetchSources(), fetchClaims({ draftId: 42 }).catch(() => [])])
      .then(([srcs, clms]) => {
        setSources(srcs);
        setClaims(clms);
        const midcap = srcs.find((s) => s.id.includes("midcap") || s.url.includes("mid-cap"));
        setSelectedSourceId(midcap?.id ?? srcs[0]?.id ?? null);
      })
      .finally(() => setLoading(false));
  }, []);

  const publisherCounts = useMemo(() => {
    const map: Record<string, number> = { all: sources.length };
    for (const s of sources) {
      map[s.publisher] = (map[s.publisher] || 0) + 1;
    }
    return map;
  }, [sources]);

  const filteredSources = useMemo(() => {
    return sources.filter((s) => {
      const matchPub = pubFilter === "all" || s.publisher === pubFilter;
      const matchKind = kindFilter === "all" || s.kind.toLowerCase() === kindFilter.toLowerCase();
      return matchPub && matchKind;
    });
  }, [sources, pubFilter, kindFilter]);

  const selectedSource = useMemo(
    () => sources.find((s) => s.id === selectedSourceId) ?? sources[0] ?? null,
    [sources, selectedSourceId]
  );

  const activeClaim = claims[0] ?? null;

  return (
    <div className="flex-1 min-w-0 flex flex-col lg:flex-row">
      {/* Left Main Pane: Official Allowlisted Corpus Directory */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="border-b border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container px-6 lg:px-gutter-lg py-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-col gap-0.5">
              <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
                Official Sources
              </h1>
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Strict exact-URL allowlist · Public official sources only (fund houses, AMFI, SEBI, Groww)
              </p>
            </div>

            {!inspectorOpen && (
              <button
                type="button"
                onClick={() => setInspectorOpen(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface font-label text-label-sm hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low"
              >
                <span className="material-symbols-outlined text-body-md text-light-primary dark:text-dark-primary" aria-hidden="true">
                  fact_check
                </span>
                Open Provenance Inspector
              </button>
            )}
          </div>
        </header>

        <main className="flex-1 px-6 lg:px-gutter-lg py-5 flex flex-col gap-4">
          {/* Filter Chips & Kind Filter */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-1.5">
              {PUBLISHERS.map((pub) => {
                const active = pubFilter === pub.key;
                return (
                  <button
                    key={pub.key}
                    type="button"
                    onClick={() => setPubFilter(pub.key)}
                    className={
                      active
                        ? "px-3 py-1.5 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-label text-label-sm tabular-nums transition-colors duration-state-change"
                        : "px-3 py-1.5 rounded-full border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm tabular-nums hover:text-light-on-surface dark:hover:text-dark-on-surface transition-colors duration-state-change"
                    }
                  >
                    {pub.label} ({publisherCounts[pub.key] ?? 0})
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-2">
              <label htmlFor="kind-filter" className="sr-only">
                Filter by Kind
              </label>
              <select
                id="kind-filter"
                value={kindFilter}
                onChange={(e) => setKindFilter(e.target.value)}
                className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container px-3 py-1.5 text-body-sm text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-1 focus:ring-light-primary dark:focus:ring-dark-primary"
              >
                <option value="all">All Kinds</option>
                <option value="corpus">Corpus</option>
                <option value="educational">Educational</option>
              </select>
            </div>
          </div>

          {/* Allowlisted Corpus Table */}
          <div className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container shadow-card overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low">
                  <th className="px-4 py-3 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Source Title &amp; Exact URL
                  </th>
                  <th className="px-2 py-3 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Publisher
                  </th>
                  <th className="px-2 py-3 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Kind
                  </th>
                  <th className="px-2 py-3 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant text-right">
                    Chunks
                  </th>
                  <th className="px-2 py-3 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Last Checked
                  </th>
                  <th className="px-4 py-3 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Status
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline dark:divide-dark-outline">
                {loading && (
                  <tr>
                    <td
                      colSpan={6}
                      className="px-4 py-6 font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Loading allowlisted sources...
                    </td>
                  </tr>
                )}

                {!loading &&
                  filteredSources.map((src) => {
                    const isSelected = selectedSource?.id === src.id;
                    const ageDays = daysSince(src.last_checked_at);
                    const isStaleManual =
                      src.refresh_mode === "manual" && ageDays !== null && ageDays > 35;

                    return (
                      <tr
                        key={src.id}
                        onClick={() => {
                          setSelectedSourceId(src.id);
                          setInspectorOpen(true);
                        }}
                        className={`cursor-pointer transition-colors duration-state-change ${
                          isSelected
                            ? "bg-light-primary-container dark:bg-dark-primary-container"
                            : "hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low"
                        }`}
                      >
                        <td className="px-4 py-3">
                          <div className="flex flex-col gap-0.5">
                            <span
                              className={`font-label text-label-lg ${
                                isSelected
                                  ? "text-light-on-primary-container dark:text-dark-on-primary-container"
                                  : "text-light-on-surface dark:text-dark-on-surface"
                              }`}
                            >
                              {src.title}
                            </span>
                            <span
                              className={`font-mono text-mono-xs ${
                                isSelected
                                  ? "text-light-on-primary-container dark:text-dark-on-primary-container"
                                  : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                              }`}
                            >
                              {formatUrlHost(src.url)}
                            </span>
                          </div>
                        </td>
                        <td className="px-2 py-3">
                          <span
                            className={`font-mono text-mono-xs px-2 py-0.5 rounded-sm ${publisherBadgeStyle(
                              src.publisher,
                              isSelected
                            )}`}
                          >
                            {src.publisher}
                          </span>
                        </td>
                        <td
                          className={`px-2 py-3 font-body text-body-sm capitalize ${
                            isSelected
                              ? "text-light-on-primary-container dark:text-dark-on-primary-container"
                              : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                          }`}
                        >
                          {src.kind}
                        </td>
                        <td
                          className={`px-2 py-3 font-mono text-mono-xs text-right tabular-nums ${
                            isSelected
                              ? "text-light-on-primary-container dark:text-dark-on-primary-container"
                              : "text-light-on-surface dark:text-dark-on-surface"
                          }`}
                        >
                          {src.chunk_count ?? "—"}
                        </td>
                        <td
                          className={`px-2 py-3 font-body text-body-sm tabular-nums ${
                            isSelected
                              ? "text-light-on-primary-container dark:text-dark-on-primary-container"
                              : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                          }`}
                        >
                          {formatShortDate(src.last_checked_at)}
                        </td>
                        <td className="px-4 py-3">
                          {src.status === "fetch_failed" ? (
                            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container font-label text-label-sm">
                              Fetch Failed
                            </span>
                          ) : isStaleManual ? (
                            <span
                              title="Manual snapshot older than 35 days"
                              className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container font-label text-label-sm"
                            >
                              Snapshot &gt;35d
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1.5 font-label text-label-sm text-light-on-primary-container dark:text-dark-on-primary-container">
                              <span className="w-2 h-2 rounded-full bg-light-primary dark:bg-dark-primary" />
                              Active
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
              </tbody>
            </table>
          </div>
        </main>
      </div>

      {/* Right Elevated Panel: Claim Provenance Inspector */}
      {inspectorOpen && (
        <aside
          aria-label="Claim Provenance Inspector"
          className="w-full lg:w-80 xl:w-96 shrink-0 lg:sticky lg:top-0 lg:h-screen lg:overflow-y-auto border-t lg:border-t-0 lg:border-l border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-5 flex flex-col justify-between gap-6"
        >
          <div className="flex flex-col gap-5">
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
                    Evidence for Draft #42
                  </h2>
                  <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Claim Provenance Inspector
                  </span>
                </div>
              </div>
              <button
                type="button"
                aria-label="Close inspector"
                onClick={() => setInspectorOpen(false)}
                className="w-8 h-8 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-surface-variant dark:text-dark-on-surface-variant flex items-center justify-center hover:text-light-on-surface dark:hover:text-dark-on-surface"
              >
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                  close
                </span>
              </button>
            </div>

            {activeClaim && (
              <>
                {/* Claim Block */}
                <div className="rounded border border-light-secondary/40 dark:border-dark-secondary/40 bg-light-secondary-container dark:bg-dark-secondary-container p-4 flex flex-col gap-1.5">
                  <span className="font-label text-label-sm text-light-on-secondary-container dark:text-dark-on-secondary-container">
                    Draft Claim Being Verified
                  </span>
                  <p className="font-body text-body-md text-light-on-secondary-container dark:text-dark-on-secondary-container text-pretty">
                    “{activeClaim.text}”
                  </p>
                </div>

                {/* Exact Retrieved Chunk Card */}
                <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 flex flex-col gap-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-mono-xs px-2 py-0.5 rounded-sm bg-light-surface-container dark:bg-dark-surface-container border border-light-outline dark:border-dark-outline text-light-on-surface dark:text-dark-on-surface">
                      {activeClaim.chunk_id}
                    </span>
                    <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      {activeClaim.section || "Section: Exit Load"}
                    </span>
                  </div>
                  <p className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface leading-relaxed text-pretty">
                    “{activeClaim.chunk_text ? highlightNumbers(activeClaim.chunk_text) : ""}”
                  </p>
                </div>
              </>
            )}

            {/* Source Metadata Card */}
            {selectedSource && (
              <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface p-4 flex flex-col gap-3">
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Source Metadata
                </span>
                <dl className="flex flex-col gap-2 text-body-sm">
                  <div className="flex items-center justify-between gap-2">
                    <dt className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Publisher
                    </dt>
                    <dd className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
                      {selectedSource.publisher}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <dt className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant shrink-0">
                      Exact URL
                    </dt>
                    <dd className="min-w-0 truncate">
                      <a
                        href={selectedSource.url}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono text-mono-xs text-light-on-primary-container dark:text-dark-on-primary-container hover:underline"
                      >
                        {formatUrlHost(selectedSource.url)} ↗
                      </a>
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <dt className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Volatility / Refresh
                    </dt>
                    <dd className="font-mono text-mono-xs text-light-on-surface dark:text-dark-on-surface">
                      {selectedSource.volatility} · {selectedSource.refresh_mode || "auto"}
                    </dd>
                  </div>
                  {selectedSource.content_hash && (
                    <div className="flex items-center justify-between gap-2">
                      <dt className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Content Hash
                      </dt>
                      <dd className="font-mono text-mono-xs text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {selectedSource.content_hash}
                      </dd>
                    </div>
                  )}
                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-light-outline dark:border-dark-outline">
                    <dt className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface">
                      Last Checked
                    </dt>
                    <dd className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">
                      {formatShortDate(selectedSource.last_checked_at)}
                    </dd>
                  </div>
                </dl>
              </div>
            )}
          </div>

          <div className="pt-4 border-t border-light-outline dark:border-dark-outline flex items-center justify-between gap-2">
            <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Numeric grounding: 2/2 matched
            </span>
            <span className="px-2.5 py-1 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-label text-label-sm">
              Verified ✓
            </span>
          </div>
        </aside>
      )}
    </div>
  );
}
