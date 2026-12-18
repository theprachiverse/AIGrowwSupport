import React from "react";
import type { ReviewerFlag } from "@/lib/types";

interface FlagChipProps {
  flag: ReviewerFlag;
}

export function FlagChip({ flag }: FlagChipProps) {
  const isPrivacyOrWarning = flag.layer === "privacy" || flag.code === "pii_redacted";

  if (isPrivacyOrWarning) {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container font-label text-label-sm"
      >
        <span className="material-symbols-outlined text-body-sm" aria-hidden="true">
          shield_lock
        </span>
        <span>{flag.message}</span>
      </span>
    );
  }

  return (
    <span
      role="status"
      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container font-label text-label-sm"
    >
      <span className="material-symbols-outlined text-body-sm" aria-hidden="true">
        flag
      </span>
      <span>{flag.message}</span>
    </span>
  );
}
