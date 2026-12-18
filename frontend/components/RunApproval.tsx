"use client";

import Link from "next/link";
import React from "react";
import { Icon, Panel, StatusPill, buttonClass } from "@/components/ui";
import { actionStatusLabel, actionStatusTone, actionTypeLabel, approvalSummary } from "@/lib/pulse";
import type { WeeklyRunDetail } from "@/lib/types";

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

/** Where this run's outbound actions stand. Deciding happens on the Approvals screen, one hash-bound action at a time. */
export function RunApproval({ run }: { run: WeeklyRunDetail }) {
  const summary = approvalSummary(run.actions);
  return (
    <Panel
      title="Approval"
      description="Nothing leaves GrowwAI without a person approving that exact action"
      action={<StatusPill tone={summary.tone}>{summary.label}</StatusPill>}
    >
      {run.actions.length === 0 ? (
        <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
          Actions are created once the pulse and explainer pass validation.
        </p>
      ) : (
        <ul className="flex flex-col divide-y divide-light-outline dark:divide-dark-outline -mt-1">
          {run.actions.map((a) => (
            <li key={a.id} className="py-2.5 flex items-center justify-between gap-3">
              <span className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">{actionTypeLabel(a.type)}</span>
              <StatusPill tone={actionStatusTone(a.status)}>{actionStatusLabel(a.status)}</StatusPill>
            </li>
          ))}
        </ul>
      )}
      <Link
        href="/approvals"
        className={buttonClass(summary.awaiting > 0 ? "primary" : "secondary", "md", "w-full mt-4")}
      >
        {summary.awaiting > 0 ? "Review & decide" : "Open approvals"}
        <Icon name="arrow_forward" className="text-title-md" />
      </Link>
    </Panel>
  );
}

/** The canonical explainer drafted from this week's top confusion, with the source behind each bullet. */
export function ExplainerBrief({ run }: { run: WeeklyRunDetail }) {
  const ex = run.explainer;
  if (!ex) {
    return (
      <Panel title="Canonical explainer">
        <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
          No explainer was drafted for this run.
        </p>
      </Panel>
    );
  }
  return (
    <Panel
      title="Canonical explainer"
      description={ex.title}
      action={
        <span className="font-mono text-mono-xs text-light-on-surface-variant dark:text-dark-on-surface-variant pt-1">
          {ex.code || `CE-${ex.id}`}
        </span>
      }
    >
      <ul className="flex flex-col gap-3">
        {ex.bullets.map((b, i) => (
          <li key={i} className="flex gap-2.5">
            <span className="w-1 h-1 mt-2.5 rounded-full bg-light-primary dark:bg-dark-primary shrink-0" aria-hidden="true" />
            <div className="flex flex-col gap-0.5 min-w-0">
              <span className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface text-pretty">{b.text}</span>
              {b.source_label && (
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Source: {b.source_label}
                </span>
              )}
            </div>
          </li>
        ))}
      </ul>
      {ex.links.length > 0 && (
        <div className="mt-4 pt-3 border-t border-light-outline dark:border-dark-outline flex flex-col gap-1.5">
          {ex.links.map((url) => (
            <a
              key={url}
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-label text-label-sm rounded text-light-primary dark:text-dark-primary hover:underline underline-offset-2 break-all"
            >
              <Icon name="open_in_new" className="text-body-sm" />
              {hostOf(url)}
              <span className="sr-only"> (opens in a new tab)</span>
            </a>
          ))}
        </div>
      )}
    </Panel>
  );
}
