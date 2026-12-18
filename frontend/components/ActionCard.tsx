"use client";

import React, { useState } from "react";
import { PayloadPreview } from "@/components/PayloadPreview";
import { ValidatorList } from "@/components/ValidatorList";
import { buttonClass, Icon } from "@/components/ui";
import { ApiError } from "@/lib/api";
import type { PendingActionItem } from "@/lib/types";

interface ActionCardProps {
  action: PendingActionItem;
  defaultExpanded?: boolean;
  onApprove: (actionId: number, payloadHash: string) => Promise<void>;
  onReject: (actionId: number) => Promise<void>;
  /** Sends a reviewed, executed Gmail draft. Only offered to approvers while the API reports it as sendable. */
  onSend?: (draftId: number, payloadHash: string) => Promise<void>;
  onMarkVerified: (actionId: number, outcome: "executed" | "not_executed") => Promise<void>;
  onReload: () => Promise<void>;
  /** False for the `support` role: the API refuses these decisions, so the buttons are not offered. */
  canDecide?: boolean;
}

function actionMeta(action: PendingActionItem) {
  switch (action.type) {
    case "GDOC_APPEND_PULSE":
      return {
        icon: "description",
        iconBg:
          "bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container",
        title: "Append Weekly Pulse to Google Doc",
        ctaLabel: "Approve & Execute This Action",
        footerNote: "Single-action sign-off required",
        previewVariant: "terminal" as const,
        previewLabel: "EXACT MCP PAYLOAD PREVIEW · UTF-8",
      };
    case "GMAIL_DRAFT_PULSE":
      return {
        icon: "mail",
        iconBg:
          "bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container",
        title: "Create Gmail Draft for Growth Team",
        ctaLabel: "Approve Draft Creation",
        footerNote: "Creates draft only (never auto-sent)",
        previewVariant: "email" as const,
        previewLabel: "Exact Gmail Draft Body",
      };
    case "GMAIL_SEND_PULSE":
      return {
        icon: "send",
        iconBg:
          "bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container",
        title: "Send Pulse Email to Growth Team",
        ctaLabel: "Send",
        footerNote: "Sent by an approver after reviewing the draft",
        previewVariant: "email" as const,
        previewLabel: "Exact Email Body Sent",
      };
    case "GDOC_APPEND_EXPLAINER":
      return {
        icon: "description",
        iconBg:
          "bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container",
        title: "Append Canonical Explainer to Google Doc",
        ctaLabel: "Approve & Execute",
        footerNote: "Single-action sign-off required",
        previewVariant: "terminal" as const,
        previewLabel: "EXACT MCP PAYLOAD PREVIEW · UTF-8",
      };
    case "PUBLISH_CANONICAL_EXPLAINER":
      return {
        icon: "hub",
        iconBg:
          "bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container",
        title: `Publish Canonical Explainer to Agentic RAG${
          action.destination.heading ? ` (${action.destination.heading.split(" ")[0]})` : ""
        }`,
        ctaLabel: "Approve & Publish",
        footerNote: "Internal canonical store · Zero external MCP write",
        previewVariant: "terminal" as const,
        previewLabel: "CANONICAL EXPLAINER PUBLISH PAYLOAD",
      };
    default:
      return {
        icon: "task_alt",
        iconBg:
          "bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container",
        title: action.type,
        ctaLabel: "Approve & Execute",
        footerNote: "Single-action sign-off required",
        previewVariant: "terminal" as const,
        previewLabel: "EXACT PAYLOAD PREVIEW",
      };
  }
}

function StatusBadge({ status }: { status: PendingActionItem["status"] }) {
  if (status === "executed" || status === "approved") {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-label text-label-sm shrink-0"
      >
        <span className="material-symbols-outlined material-symbols-filled text-body-sm text-light-primary dark:text-dark-primary" aria-hidden="true">
          check_circle
        </span>
        {status === "executed" ? "Executed" : "Approved"}
      </span>
    );
  }
  if (status === "rejected" || status === "failed" || status === "expired") {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container font-label text-label-sm shrink-0"
      >
        {status.charAt(0).toUpperCase() + status.slice(1)}
      </span>
    );
  }
  return (
    <span
      role="status"
      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container font-label text-label-sm shrink-0"
    >
      <span className="w-1.5 h-1.5 rounded-full bg-light-warning dark:bg-dark-warning" aria-hidden="true" />
      {status === "needs_verification" ? "Needs Verification" : "Awaiting Approval"}
    </span>
  );
}

export function ActionCard({
  action,
  defaultExpanded = true,
  onApprove,
  onReject,
  onSend,
  onMarkVerified,
  onReload,
  canDecide = true,
}: ActionCardProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [busy, setBusy] = useState(false);
  const [conflictMsg, setConflictMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [confirmSend, setConfirmSend] = useState(false);
  const [emailView, setEmailView] = useState<"rendered" | "plain">("rendered");

  const meta = actionMeta(action);
  const shortHash =
    action.payload_hash.length > 12
      ? `${action.payload_hash.slice(0, 4)}...${action.payload_hash.slice(-4)}`
      : action.payload_hash;

  const handleApprove = async () => {
    setBusy(true);
    setConflictMsg(null);
    setErrorMsg(null);
    try {
      await onApprove(action.id, action.payload_hash);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setConflictMsg("Content changed; review again. Reloaded latest payload from server.");
        await onReload();
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Approval failed");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async () => {
    setBusy(true);
    setConflictMsg(null);
    setErrorMsg(null);
    try {
      await onReject(action.id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Rejection failed");
    } finally {
      setBusy(false);
    }
  };

  const handleSend = async () => {
    if (!onSend) return;
    setBusy(true);
    setConflictMsg(null);
    setErrorMsg(null);
    try {
      await onSend(action.id, action.payload_hash);
      setConfirmSend(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setErrorMsg(err.message || "This email cannot be sent right now.");
        await onReload();
      } else {
        setErrorMsg(err instanceof Error ? err.message : "Send failed");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async (outcome: "executed" | "not_executed") => {
    setBusy(true);
    setErrorMsg(null);
    try {
      await onMarkVerified(action.id, outcome);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Verification failed");
    } finally {
      setBusy(false);
    }
  };

  const isDoc = action.destination.kind === "google_doc";
  const isDraft = action.type === "GMAIL_DRAFT_PULSE";
  const isSend = action.type === "GMAIL_SEND_PULSE";
  const reviewUrl = action.external_url || null;
  const send = action.send ?? null;
  const showSend = isDraft && action.status === "executed" && send !== null && canDecide && !!onSend;

  const toText = Array.isArray(action.destination.to)
    ? action.destination.to.join(", ")
    : action.destination.to;

  return (
    <article className="rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container shadow-card p-5 flex flex-col gap-4">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3 min-w-0">
          <div className={`w-10 h-10 rounded flex items-center justify-center shrink-0 ${meta.iconBg}`}>
            <span className="material-symbols-outlined text-headline-md" aria-hidden="true">
              {meta.icon}
            </span>
          </div>
          <div className="flex flex-col gap-1.5 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-mono-xs px-2 py-0.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline dark:border-dark-outline text-light-on-surface dark:text-dark-on-surface">
                {action.type}
              </span>
              {action.destination.kind === "google_doc" && action.destination.doc_title && (
                <a
                  href={action.destination.doc_url || "#"}
                  target={action.destination.doc_url ? "_blank" : undefined}
                  rel="noreferrer"
                  className="font-mono text-mono-xs px-2 py-0.5 rounded-sm bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container hover:underline"
                >
                  {action.destination.doc_title} ↗
                </a>
              )}
              {action.type === "GMAIL_DRAFT_PULSE" && (
                <span className="px-2.5 py-0.5 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container font-label text-label-sm">
                  Draft Only (Never Auto-Sent)
                </span>
              )}
              <span className="font-mono text-mono-xs px-2 py-0.5 rounded-sm bg-light-surface-container-low dark:bg-dark-surface-container-low text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                hash: {shortHash}
              </span>
              {action.weekly_run && (
                <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {action.weekly_run.iso_year}-W{String(action.weekly_run.iso_week).padStart(2, "0")}
                </span>
              )}
            </div>

            <h2 className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
              {meta.title}
            </h2>

            {isDoc && action.status === "awaiting_approval" && action.destination.new_doc && (
              <p className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                No document is configured, so a new Google Doc is created when this is approved; later pulses reuse it.
              </p>
            )}

            {(isDraft || isSend) && (toText || action.destination.subject || action.destination.heading) && (
              <p className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {toText ? `To: ${toText} · ` : ""}
                Subject: {action.destination.subject || action.destination.heading}
              </p>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <StatusBadge status={action.status} />
          <button
            type="button"
            aria-expanded={expanded}
            aria-label={expanded ? "Collapse payload preview" : "Expand payload preview"}
            onClick={() => setExpanded((v) => !v)}
            className="w-8 h-8 rounded border border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface text-light-on-surface-variant dark:text-dark-on-surface-variant flex items-center justify-center hover:text-light-on-surface dark:hover:text-dark-on-surface hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low transition-colors duration-state-change"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">
              {expanded ? "expand_less" : "expand_more"}
            </span>
          </button>
        </div>
      </header>

      {conflictMsg && (
        <div
          role="alert"
          className="rounded border border-light-warning/50 dark:border-dark-warning/50 bg-light-warning-container dark:bg-dark-warning-container px-4 py-2.5 text-body-sm text-light-on-warning-container dark:text-dark-on-warning-container"
        >
          <strong>409 Hash Conflict:</strong> {conflictMsg}
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="rounded border border-light-error/50 dark:border-dark-error/50 bg-light-error-container dark:bg-dark-error-container px-4 py-2.5 text-body-sm text-light-on-error-container dark:text-dark-on-error-container"
        >
          {errorMsg}
        </div>
      )}

      {expanded && (
        <>
          {action.payload_html && (
            <div className="flex flex-col gap-2">
              <div role="tablist" aria-label="Email preview format" className="inline-flex self-start rounded border border-light-outline dark:border-dark-outline p-0.5">
                {(["rendered", "plain"] as const).map((v) => (
                  <button
                    key={v}
                    type="button"
                    role="tab"
                    aria-selected={emailView === v}
                    onClick={() => setEmailView(v)}
                    className={buttonClass(emailView === v ? "primary" : "ghost", "sm")}
                  >
                    {v === "rendered" ? "Email as sent" : "Plain text"}
                  </button>
                ))}
              </div>
              {emailView === "rendered" && (
                <iframe
                  title="Email preview"
                  sandbox=""
                  referrerPolicy="no-referrer"
                  srcDoc={action.payload_html}
                  className="w-full h-[560px] rounded border border-light-outline dark:border-dark-outline bg-white"
                />
              )}
            </div>
          )}
          {(!action.payload_html || emailView === "plain") && (
            <PayloadPreview
              payload={action.payload_preview}
              payloadHash={action.payload_hash}
              variant={meta.previewVariant}
              label={meta.previewLabel}
            />
          )}

          <ValidatorList validators={action.validators} />
        </>
      )}

      {/* Individual Action Footer */}
      <footer className="flex flex-wrap items-center justify-between gap-3 pt-3 border-t border-light-outline dark:border-dark-outline">
        <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant">
          {action.status === "executed" && action.external_ref
            ? `Executed · ref: ${action.external_ref}${action.approved_by ? ` · by ${action.approved_by}` : ""}`
            : action.status === "needs_verification"
              ? `Check destination for marker "ref: A-${action.id}" before choosing an outcome`
              : meta.footerNote}
        </span>

        {action.status === "awaiting_approval" && !canDecide && (
          <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Approver role required to decide
          </span>
        )}

        {action.status === "awaiting_approval" && canDecide && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={handleReject}
              className="px-3.5 py-2 rounded bg-transparent text-light-on-error-container dark:text-dark-on-error-container font-label text-label-lg hover:bg-light-error-container dark:hover:bg-dark-error-container transition-colors duration-state-change ease-state-change disabled:opacity-50"
            >
              Reject
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={handleApprove}
              className="shrink-0 inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-lg hover:opacity-90 transition-opacity duration-state-change ease-state-change disabled:opacity-50"
            >
              {busy ? "Processing..." : meta.ctaLabel}
            </button>
          </div>
        )}

        {action.status === "needs_verification" && canDecide && (
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => handleVerify("not_executed")}
              className="px-3.5 py-2 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface font-label text-label-lg hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low disabled:opacity-50"
            >
              Not Found — Retry Approval
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => handleVerify("executed")}
              className="px-4 py-2 rounded bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-lg hover:opacity-90 disabled:opacity-50"
            >
              Mark Verified (Executed)
            </button>
          </div>
        )}

        {action.status === "executed" && (reviewUrl || isDraft) && (
          <div className="flex flex-wrap items-center gap-2">
            {reviewUrl && (
              <a href={reviewUrl} target="_blank" rel="noreferrer" className={buttonClass("secondary", "sm")}>
                <Icon name={isDoc ? "description" : isSend ? "outbox" : "drafts"} className="text-body-md" />
                {isDoc ? "Review document" : isSend ? "Open sent mail" : "Review draft in Gmail"}
                <Icon name="open_in_new" className="text-body-md" />
              </a>
            )}
            {showSend && send.action_id === null && send.can_send && !confirmSend && (
              <button type="button" onClick={() => setConfirmSend(true)} className={buttonClass("primary", "sm")}>
                <Icon name="send" className="text-body-md" />
                Send email
              </button>
            )}
            {showSend && send.action_id !== null && (
              <span className="inline-flex items-center gap-1.5 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                <Icon name={send.status === "executed" ? "check_circle" : "schedule"} filled className="text-body-md" />
                {send.status === "executed" ? "Sent" : send.status === "needs_verification" ? "Send needs verification" : "Sending…"}
                {send.url && send.status === "executed" && (
                  <a href={send.url} target="_blank" rel="noreferrer" className="underline underline-offset-2">
                    open sent mail
                  </a>
                )}
              </span>
            )}
            {showSend && !send.enabled && (
              <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Sending is switched off (GMAIL_SEND_ENABLED)
              </span>
            )}
          </div>
        )}
      </footer>

      {confirmSend && showSend && (
        <div
          role="alertdialog"
          aria-labelledby={`send-title-${action.id}`}
          className="rounded border border-light-warning/50 dark:border-dark-warning/50 bg-light-warning-container dark:bg-dark-warning-container px-4 py-3 flex flex-wrap items-center justify-between gap-3"
        >
          <p id={`send-title-${action.id}`} className="text-body-sm text-light-on-warning-container dark:text-dark-on-warning-container">
            Send this email to <strong>{toText || "the configured recipients"}</strong> now? It is delivered immediately and
            cannot be unsent. You have reviewed the draft shown above.
          </p>
          <div className="flex items-center gap-2">
            <button type="button" disabled={busy} onClick={() => setConfirmSend(false)} className={buttonClass("secondary", "sm")}>
              Cancel
            </button>
            <button type="button" disabled={busy} onClick={handleSend} className={buttonClass("primary", "sm")}>
              {busy ? "Sending…" : "Send now"}
            </button>
          </div>
        </div>
      )}
    </article>
  );
}
