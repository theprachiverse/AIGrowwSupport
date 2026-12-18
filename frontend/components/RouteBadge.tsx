import React from "react";
import type { DraftRoute } from "@/lib/types";

interface RouteBadgeProps {
  route: DraftRoute;
  explainerCode?: string | null;
}

export function RouteBadge({ route, explainerCode }: RouteBadgeProps) {
  if (route === "CANONICAL_REUSE") {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container font-mono text-mono-xs"
      >
        <span className="material-symbols-outlined text-body-sm" aria-hidden="true">
          hub
        </span>
        <span>
          Canonical Reuse{explainerCode ? ` · ${explainerCode}` : ""}
        </span>
      </span>
    );
  }

  if (route === "FACTUAL_LOOKUP") {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-mono text-mono-xs"
      >
        <span className="material-symbols-outlined text-body-sm" aria-hidden="true">
          menu_book
        </span>
        <span>Factual Lookup</span>
      </span>
    );
  }

  return (
    <span
      role="status"
      className="inline-flex items-center px-2.5 py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-low border border-light-outline dark:border-dark-outline text-light-on-surface-variant dark:text-dark-on-surface-variant font-mono text-mono-xs"
    >
      {String(route).replace(/_/g, " ")}
    </span>
  );
}
