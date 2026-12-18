import React from "react";
import type { ActionValidator } from "@/lib/types";

interface ValidatorListProps {
  validators: ActionValidator[];
}

export function ValidatorList({ validators }: ValidatorListProps) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {validators.map((v) => {
        const label = v.detail ? v.detail : v.name.replace(/_/g, " ");
        return (
          <span
            key={v.name}
            title={v.name}
            className={
              v.passed
                ? "px-2.5 py-1 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-label text-label-sm tabular-nums"
                : "px-2.5 py-1 rounded-full bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container font-label text-label-sm tabular-nums"
            }
          >
            {v.passed ? "✓" : "✕"} {label}
          </span>
        );
      })}
    </div>
  );
}
