"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ActionCard } from "@/components/ActionCard";
import {
  approveAction,
  fetchAllActions,
  markActionVerified,
  rejectAction,
} from "@/lib/api";
import { useMe } from "@/lib/useMe";
import type { PendingActionItem } from "@/lib/types";

type ApprovalTab = "awaiting_approval" | "executed" | "needs_verification" | "rejected";

const TABS: { key: ApprovalTab; label: string }[] = [
  { key: "awaiting_approval", label: "Awaiting Approval" },
  { key: "executed", label: "Executed" },
  { key: "needs_verification", label: "Needs Verification" },
  { key: "rejected", label: "Rejected" },
];

export default function ApprovalsPage() {
  const [actions, setActions] = useState<PendingActionItem[]>([]);
  const [activeTab, setActiveTab] = useState<ApprovalTab>("awaiting_approval");
  const [loading, setLoading] = useState(true);
  const me = useMe();

  const loadActions = useCallback(async () => {
    try {
      const data = await fetchAllActions();
      setActions(data);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadActions();
  }, [loadActions]);

  const counts = useMemo(() => {
    const map: Record<ApprovalTab, number> = {
      awaiting_approval: 0,
      executed: 0,
      needs_verification: 0,
      rejected: 0,
    };
    for (const a of actions) {
      if (a.status in map) {
        map[a.status as ApprovalTab] += 1;
      }
    }
    return map;
  }, [actions]);

  const visibleActions = useMemo(
    () => actions.filter((a) => a.status === activeTab),
    [actions, activeTab]
  );

  return (
    <>
      {/* Top Header Bar */}
      <header className="border-b border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container px-6 lg:px-gutter-xl py-5">
        <div className="max-w-5xl mx-auto flex flex-col gap-4">
          <div className="flex flex-col gap-0.5">
            <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
              Approval Gate
            </h1>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Explicit single-action human sign-off before any write to Google Docs, Gmail, or Canonical RAG
            </p>
          </div>

          {/* Amber Security Callout Banner */}
          <div
            role="note"
            className="rounded border border-light-warning/50 dark:border-dark-warning/50 bg-light-warning-container dark:bg-dark-warning-container px-4 py-3 flex items-center gap-3"
          >
            <span
              className="material-symbols-outlined material-symbols-filled text-headline-md text-light-on-warning-container dark:text-dark-on-warning-container shrink-0"
              aria-hidden="true"
            >
              security
            </span>
            <p className="font-body text-body-sm text-light-on-warning-container dark:text-dark-on-warning-container">
              Human-in-the-loop protection active: Nothing leaves GrowwAI to Google Docs or Gmail without an explicit, hash-verified approval for that specific action.
            </p>
          </div>
        </div>
      </header>

      {/* Main Approval Queue */}
      <main className="flex-1 px-6 lg:px-gutter-xl py-6">
        <div className="max-w-5xl mx-auto flex flex-col gap-5">
          {/* Status Tabs — Strictly NO bulk selection or Approve All controls */}
          <section aria-label="Approval status tabs" className="flex items-center justify-between gap-4">
            <div
              role="tablist"
              aria-label="Approval queue status"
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

          {/* Vertical Stack of Individual Action Cards */}
          <section aria-label="Individual MCP approval actions" className="flex flex-col gap-4">
            {loading && (
              <div className="flex flex-col gap-4 animate-pulse" aria-label="Loading pending actions">
                {[0, 1].map((idx) => (
                  <div
                    key={idx}
                    className="h-44 rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-5"
                  />
                ))}
              </div>
            )}

            {!loading && visibleActions.length === 0 && (
              <div className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-10 text-center flex flex-col items-center gap-2">
                <span
                  className="material-symbols-outlined text-display-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  aria-hidden="true"
                >
                  task_alt
                </span>
                <p className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
                  No actions in {TABS.find((t) => t.key === activeTab)?.label}
                </p>
                <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Actions generated by the Weekly Product Pulse loop appear here for individual hash-bound sign-off.
                </p>
              </div>
            )}

            {!loading &&
              visibleActions.map((action, idx) => (
                <ActionCard
                  key={action.id}
                  action={action}
                  defaultExpanded={idx < 2 || activeTab === "needs_verification"}
                  canDecide={me?.role === "approver"}
                  onApprove={async (id, hash) => {
                    await approveAction(id, hash);
                    await loadActions();
                  }}
                  onReject={async (id) => {
                    await rejectAction(id);
                    await loadActions();
                  }}
                  onMarkVerified={async (id, outcome) => {
                    await markActionVerified(id, outcome);
                    await loadActions();
                  }}
                  onReload={loadActions}
                />
              ))}
          </section>
        </div>
      </main>
    </>
  );
}
