import React from "react";
import { formatRunStatus, runTone, type RunTone } from "@/lib/pulse";

const BADGE: Record<RunTone, string> = {
  ok: "bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container",
  bad: "bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container",
  pending:
    "bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container",
};

const DOT: Record<RunTone, string> = {
  ok: "bg-light-primary dark:bg-dark-primary",
  bad: "bg-light-error dark:bg-dark-error",
  pending: "bg-light-warning dark:bg-dark-warning",
};

export function RunStatusBadge({ status }: { status: string }) {
  const tone = runTone(status);
  return (
    <span
      role="status"
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-label text-label-sm ${BADGE[tone]}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${DOT[tone]}`} aria-hidden="true" />
      <span>{formatRunStatus(status)}</span>
    </span>
  );
}
