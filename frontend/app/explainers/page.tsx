"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ExplainerCard } from "@/components/ExplainerCard";
import { SourcesDrawer } from "@/components/SourcesDrawer";
import { fetchExplainers, retireExplainer } from "@/lib/api";
import { useMe } from "@/lib/useMe";
import type { CanonicalExplainer } from "@/lib/types";

type ExplainerTab = "published" | "pending_approval" | "superseded" | "retired";

const TABS: { key: ExplainerTab; label: string }[] = [
  { key: "published", label: "Published" },
  { key: "pending_approval", label: "Pending Approval" },
  { key: "superseded", label: "Superseded" },
  { key: "retired", label: "Retired" },
];

export default function ExplainersPage() {
  const [explainers, setExplainers] = useState<CanonicalExplainer[]>([]);
  const [activeTab, setActiveTab] = useState<ExplainerTab>("published");
  const [loading, setLoading] = useState(true);
  const me = useMe();
  const [drawer, setDrawer] = useState<{
    open: boolean;
    explainerId: number | null;
    code: string | null;
  }>({ open: false, explainerId: null, code: null });

  const loadExplainers = useCallback(async () => {
    try {
      const data = await fetchExplainers();
      setExplainers(data);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadExplainers();
  }, [loadExplainers]);

  const counts = useMemo(() => {
    const map: Record<ExplainerTab, number> = {
      published: 0,
      pending_approval: 0,
      superseded: 0,
      retired: 0,
    };
    for (const e of explainers) {
      if (e.status in map) {
        map[e.status as ExplainerTab] += 1;
      }
    }
    return map;
  }, [explainers]);

  const kpis = useMemo(() => {
    const active = explainers.filter((e) => e.status === "published");
    const totalReuses = active.reduce((sum, e) => sum + (e.times_reused || 0), 0);
    return {
      activeCount: active.length,
      totalReuses,
      corpusCallsSaved: totalReuses * 3,
    };
  }, [explainers]);

  const visibleExplainers = useMemo(
    () => explainers.filter((e) => e.status === activeTab),
    [explainers, activeTab]
  );

  return (
    <>
      {/* Top Header Bar */}
      <header className="border-b border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container px-6 lg:px-gutter-xl py-5">
        <div className="max-w-6xl mx-auto flex flex-col gap-5">
          <div className="flex flex-col gap-0.5">
            <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
              Canonical Explainers
            </h1>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Verified facts-only explainers generated from weekly Play Store confusions and reused directly by the Response Loop.
            </p>
          </div>

          {/* KPI Strip (3 cards) */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-stretch">
            <article className="h-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface px-4 py-3.5 flex items-center justify-between gap-3">
              <div className="flex flex-col gap-0.5">
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Active Explainers
                </span>
                <span className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">
                  {kpis.activeCount}
                </span>
              </div>
              <div className="w-9 h-9 rounded bg-light-primary-container dark:bg-dark-primary-container flex items-center justify-center shrink-0">
                <span
                  className="material-symbols-outlined text-headline-md text-light-primary dark:text-dark-primary"
                  aria-hidden="true"
                >
                  auto_stories
                </span>
              </div>
            </article>

            <article className="h-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface px-4 py-3.5 flex items-center justify-between gap-3">
              <div className="flex flex-col gap-0.5">
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Total Reuses
                </span>
                <span className="font-headline text-headline-lg text-light-secondary dark:text-dark-secondary tabular-nums">
                  {kpis.totalReuses}
                </span>
              </div>
              <div className="w-9 h-9 rounded bg-light-secondary-container dark:bg-dark-secondary-container flex items-center justify-center shrink-0">
                <span
                  className="material-symbols-outlined text-headline-md text-light-secondary dark:text-dark-secondary"
                  aria-hidden="true"
                >
                  hub
                </span>
              </div>
            </article>

            <article className="h-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface px-4 py-3.5 flex items-center justify-between gap-3">
              <div className="flex flex-col gap-0.5">
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Corpus Calls Saved
                </span>
                <span className="font-headline text-headline-lg text-light-on-primary-container dark:text-dark-on-primary-container tabular-nums">
                  {kpis.corpusCallsSaved}
                </span>
              </div>
              <div className="w-9 h-9 rounded bg-light-primary-container dark:bg-dark-primary-container flex items-center justify-center shrink-0">
                <span
                  className="material-symbols-outlined text-headline-md text-light-primary dark:text-dark-primary"
                  aria-hidden="true"
                >
                  bolt
                </span>
              </div>
            </article>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 px-6 lg:px-gutter-xl py-6">
        <div className="max-w-6xl mx-auto flex flex-col gap-5">
          {/* Status Tabs */}
          <section aria-label="Explainer status tabs">
            <div
              role="tablist"
              aria-label="Explainer lifecycle status"
              className="inline-flex flex-wrap items-center p-1 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low gap-1"
            >
              {TABS.map((tab) => {
                const selected = activeTab === tab.key;
                return (
                  <button
                    key={tab.key}
                    role="tab"
                    type="button"
                    aria-selected={selected}
                    onClick={() => setActiveTab(tab.key)}
                    className={
                      selected
                        ? "px-3 py-1.5 rounded-sm bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface shadow-sm font-label text-label-lg tabular-nums transition-colors duration-state-change ease-state-change"
                        : "px-3 py-1.5 rounded-sm text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-lg tabular-nums transition-colors duration-state-change ease-state-change hover:text-light-on-surface dark:hover:text-dark-on-surface"
                    }
                  >
                    {tab.label} ({counts[tab.key]})
                  </button>
                );
              })}
            </div>
          </section>

          {/* Stack of Explainer Cards */}
          <section aria-label="Canonical explainers list" className="flex flex-col gap-4">
            {loading && (
              <div className="flex flex-col gap-4 animate-pulse" aria-label="Loading canonical explainers">
                {[0, 1].map((idx) => (
                  <div
                    key={idx}
                    className="h-52 rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-5"
                  />
                ))}
              </div>
            )}

            {!loading && visibleExplainers.length === 0 && (
              <div className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-10 text-center flex flex-col items-center gap-2">
                <span
                  className="material-symbols-outlined text-display-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  aria-hidden="true"
                >
                  auto_stories
                </span>
                <p className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
                  No explainers in {TABS.find((t) => t.key === activeTab)?.label}
                </p>
              </div>
            )}

            {!loading &&
              visibleExplainers.map((ex, idx) => (
                <ExplainerCard
                  key={ex.id}
                  explainer={ex}
                  highlighted={activeTab === "published" && idx === 0}
                  canRetire={me?.role === "approver"}
                  onRetire={async (id, reason) => {
                    await retireExplainer(id, reason);
                    await loadExplainers();
                  }}
                  onInspectSources={(id, code) =>
                    setDrawer({ open: true, explainerId: id, code })
                  }
                />
              ))}
          </section>
        </div>
      </main>

      <SourcesDrawer
        open={drawer.open}
        explainerId={drawer.explainerId}
        explainerCode={drawer.code}
        onClose={() => setDrawer({ open: false, explainerId: null, code: null })}
      />
    </>
  );
}
