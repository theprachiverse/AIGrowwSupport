"use client";

import React, { useState } from "react";
import { DraftEditor } from "@/components/DraftEditor";
import { FlagChip } from "@/components/FlagChip";
import { RouteBadge } from "@/components/RouteBadge";
import { countSentences, formatRelativeTime, formatUrlHost } from "@/lib/pii";
import type { QueueItem } from "@/lib/types";

interface DraftCardProps {
  item: QueueItem;
  defaultExpanded?: boolean;
  onApprove: (draftId: number) => Promise<void>;
  onReject: (draftId: number, reason: string) => Promise<void>;
  onEdit: (draftId: number, newBody: string) => Promise<void>;
  onInspectSources: (draftId: number, explainerCode: string | null) => void;
}

function renderQuestionWithRedactions(text: string): React.ReactNode[] {
  const parts = text.split(/(\[REDACTED_[A-Z_]+\])/g);
  return parts.map((part, idx) => {
    if (/^\[REDACTED_[A-Z_]+\]$/.test(part)) {
      return (
        <code
          key={idx}
          className="font-mono text-mono-sm px-1.5 py-0.5 rounded-sm bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container"
        >
          {part}
        </code>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function StatusPill({ status }: { status: string }) {
  if (status === "ready") {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-label text-label-sm"
      >
        Ready
      </span>
    );
  }
  if (status === "approved") {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-label text-label-sm"
      >
        Approved ✓
      </span>
    );
  }
  if (status === "flagged") {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container font-label text-label-sm"
      >
        Flagged
      </span>
    );
  }
  if (status === "rejected") {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-low text-light-on-surface-variant dark:text-dark-on-surface-variant font-label text-label-sm"
      >
        Rejected
      </span>
    );
  }
  return (
    <span
      role="status"
      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container font-label text-label-sm"
    >
      Processing…
    </span>
  );
}

export function DraftCard({
  item,
  defaultExpanded = false,
  onApprove,
  onReject,
  onEdit,
  onInspectSources,
}: DraftCardProps) {
  const { question, draft, flags } = item;
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [routingOpen, setRoutingOpen] = useState(defaultExpanded);
  const [editing, setEditing] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const isDecided = draft?.status === "approved" || draft?.status === "rejected";
  const sentences = draft ? countSentences(draft.body) : 0;

  const handleApprove = async () => {
    if (!draft) return;
    setBusy(true);
    setActionError(null);
    try {
      await onApprove(draft.id);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Approval failed");
    } finally {
      setBusy(false);
    }
  };

  const handleRejectSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft || !rejectReason.trim()) return;
    setBusy(true);
    setActionError(null);
    try {
      await onReject(draft.id, rejectReason.trim());
      setRejecting(false);
      setRejectReason("");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Rejection failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <article className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-5 flex flex-col gap-4 transition-colors duration-state-change ease-state-change">
      {/* Header Row */}
      <header className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-2 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            {flags.map((flag, i) => (
              <FlagChip key={`${flag.code}-${i}`} flag={flag} />
            ))}
            {draft && <RouteBadge route={draft.route} explainerCode={draft.explainer_code} />}
            {draft?.citation_url && !expanded && (
              <a
                href={draft.citation_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-sm border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-primary-container dark:text-dark-on-primary-container font-mono text-mono-xs hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors duration-state-change ease-state-change"
              >
                {formatUrlHost(draft.citation_url)}
              </a>
            )}
            <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
              {formatRelativeTime(question.received_at)}
            </span>
          </div>

          <h2 className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface text-balance">
            “{renderQuestionWithRedactions(question.text)}”
          </h2>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <StatusPill status={draft ? draft.status : "queued"} />
          {draft && (
            <button
              type="button"
              aria-expanded={expanded}
              aria-label={expanded ? "Collapse draft details" : "Expand draft details"}
              onClick={() => setExpanded((v) => !v)}
              className="w-8 h-8 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-surface-variant dark:text-dark-on-surface-variant flex items-center justify-center hover:text-light-on-surface dark:hover:text-dark-on-surface transition-colors duration-state-change ease-state-change"
            >
              <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                {expanded ? "expand_less" : "expand_more"}
              </span>
            </button>
          )}
        </div>
      </header>

      {/* Queued / Processing state */}
      {!draft && (
        <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low px-4 py-3 flex items-center gap-2.5 text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
          <span className="material-symbols-outlined text-title-md" aria-hidden="true">
            hourglass_top
          </span>
          <span>
            Queued for Orchestrator → Agentic RAG → Reviewer pipeline. Auto-refreshing every 5 seconds…
          </span>
        </div>
      )}

      {/* Expanded Body */}
      {draft && expanded && (
        <div className="flex flex-col gap-4">
          {/* Reply Draft Box */}
          <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low p-4 flex flex-col gap-2">
            <div className="flex items-center justify-between gap-2">
              <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {draft.route.startsWith("REFUSE") ? "Compliance Refusal Draft" : "AI Reply Draft"}
                {draft.version > 1 ? ` · v${draft.version}` : ""}
              </span>
              <span className="font-mono text-mono-xs text-light-on-primary-container dark:text-dark-on-primary-container">
                {draft.route === "CANONICAL_REUSE"
                  ? "Verified canonical match"
                  : draft.route === "FACTUAL_LOOKUP"
                    ? "Verified factual match"
                    : draft.route}
              </span>
            </div>

            {editing ? (
              <DraftEditor
                initialBody={draft.body}
                citationUrl={draft.citation_url}
                onCancel={() => setEditing(false)}
                onSave={async (newBody) => {
                  await onEdit(draft.id, newBody);
                  setEditing(false);
                }}
              />
            ) : (
              <p className="font-body text-body-md text-light-on-surface dark:text-dark-on-surface text-pretty max-w-prose">
                {draft.body}
              </p>
            )}
          </div>

          {/* Citation & Compliance Footer Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              {draft.citation_url && (
                <a
                  href={draft.citation_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-sm border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-primary-container dark:text-dark-on-primary-container font-mono text-mono-xs hover:bg-light-primary-container dark:hover:bg-dark-primary-container transition-colors duration-state-change ease-state-change"
                >
                  <span className="material-symbols-outlined text-body-sm" aria-hidden="true">
                    verified
                  </span>
                  <span>{formatUrlHost(draft.citation_url)} ↗</span>
                </a>
              )}
              <button
                type="button"
                onClick={() => onInspectSources(draft.id, draft.explainer_code)}
                className="inline-flex items-center justify-center gap-1.5 px-3 py-1 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface font-label text-label-sm transition-colors duration-state-change ease-state-change hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low"
              >
                <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                  fact_check
                </span>
                <span>Inspect Sources</span>
              </button>
            </div>
            <span className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              {draft.footer}
            </span>
          </div>

          {/* Collapsible Agent Routing Note Accordion */}
          <div className="rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface">
            <button
              type="button"
              aria-expanded={routingOpen}
              onClick={() => setRoutingOpen((v) => !v)}
              className="w-full px-3.5 py-2 flex items-center justify-between gap-2 text-left text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface transition-colors duration-state-change ease-state-change"
            >
              <span className="flex items-center gap-2">
                <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                  account_tree
                </span>
                <span className="font-label text-label-sm">Agent Routing Note</span>
              </span>
              <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                {routingOpen ? "expand_less" : "expand_more"}
              </span>
            </button>
            {routingOpen && (
              <div className="px-3.5 pb-2.5 pt-1 border-t border-light-outline dark:border-dark-outline">
                <p className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {draft.routing_note}
                </p>
              </div>
            )}
          </div>

          {/* Inline Reject Reason Form */}
          {rejecting && (
            <form
              onSubmit={handleRejectSubmit}
              className="rounded border border-light-error dark:border-dark-error bg-light-error-container dark:bg-dark-error-container p-3.5 flex flex-wrap items-center gap-2.5"
            >
              <label htmlFor={`reject-reason-${draft.id}`} className="sr-only">
                Rejection reason
              </label>
              <input
                id={`reject-reason-${draft.id}`}
                type="text"
                required
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="Reason for rejecting this draft (e.g., outdated source, imprecise wording)..."
                className="flex-1 min-w-60 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container px-3 py-1.5 text-body-sm text-light-on-surface dark:text-dark-on-surface"
              />
              <button
                type="button"
                onClick={() => setRejecting(false)}
                className="px-3 py-1.5 rounded bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface font-label text-label-sm"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={busy || !rejectReason.trim()}
                className="px-3.5 py-1.5 rounded bg-light-error text-white font-label text-label-sm hover:opacity-90 disabled:opacity-50"
              >
                Confirm Reject
              </button>
            </form>
          )}

          {actionError && (
            <div className="text-body-sm text-light-on-error-container dark:text-dark-on-error-container bg-light-error-container dark:bg-dark-error-container px-3 py-2 rounded">
              {actionError}
            </div>
          )}

          {/* Action Footer */}
          <footer className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-light-outline dark:border-dark-outline">
            <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
              {sentences}/3 sentences · {draft.citation_url ? "1/1" : "0/1"} citation · PII clean
            </span>
            <div className="flex items-center gap-2">
              {!isDecided && (
                <>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setRejecting((v) => !v)}
                    className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded bg-transparent text-light-on-error-container dark:text-dark-on-error-container font-label text-label-lg transition-colors duration-state-change ease-state-change hover:bg-light-error-container dark:hover:bg-dark-error-container disabled:opacity-50"
                  >
                    Reject
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setEditing((v) => !v)}
                    className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface font-label text-label-lg transition-colors duration-state-change ease-state-change hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low disabled:opacity-50"
                  >
                    {editing ? "Close Editor" : "Edit Draft"}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleApprove}
                    className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-lg transition-colors duration-state-change ease-state-change hover:opacity-90 disabled:opacity-50"
                  >
                    {busy ? "Approving..." : "Approve Draft"}
                  </button>
                </>
              )}
              {isDecided && (
                <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Decision recorded ({draft.status})
                </span>
              )}
            </div>
          </footer>
        </div>
      )}
    </article>
  );
}
