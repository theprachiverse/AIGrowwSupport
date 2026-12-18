"use client";

import React, { useMemo } from "react";
import { Icon, Panel, cx } from "@/components/ui";
import type { WeeklyTheme } from "@/lib/types";

interface ThemeBarChartProps {
  themes: WeeklyTheme[];
  selectedThemeId: number | null;
  totalReviews: number;
  onSelectTheme: (theme: WeeklyTheme) => void;
}

/** Ranked horizontal bars. Bar length is proportional to the largest theme, so lengths compare honestly. */
export function ThemeBarChart({ themes, selectedThemeId, totalReviews, onSelectTheme }: ThemeBarChartProps) {
  const ranked = useMemo(() => [...themes].sort((a, b) => a.rank - b.rank), [themes]);
  const maxCount = Math.max(1, ...ranked.map((t) => t.review_count));

  return (
    <Panel
      ariaLabel="Play Store Review Themes"
      title="Review themes"
      description={`${totalReviews.toLocaleString()} Play Store reviews analysed · select a theme to trace its reviews`}
      className="lg:col-span-7"
      bodyClassName="px-2 pb-3"
    >
      {ranked.length === 0 ? (
        <p className="px-3 pb-2 font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
          No themes were identified for this run.
        </p>
      ) : (
        <ol className="flex flex-col">
          {ranked.map((theme) => {
            const widthPct = Math.max(2, (theme.review_count / maxCount) * 100);
            const share = totalReviews > 0 ? Math.round((theme.review_count / totalReviews) * 100) : null;
            const isSelected = selectedThemeId === theme.id;
            return (
              <li key={theme.id}>
                <button
                  type="button"
                  onClick={() => onSelectTheme(theme)}
                  aria-label={`${theme.label}, rank ${theme.rank}, ${theme.review_count} reviews. View traced reviews`}
                  aria-haspopup="dialog"
                  className={cx(
                    "group w-full text-left grid grid-cols-[1.5rem_1fr_auto] items-center gap-x-3 gap-y-1.5 px-3 py-2.5 rounded transition-colors duration-state-change ease-state-change",
                    isSelected
                      ? "bg-light-surface-container-low dark:bg-dark-surface-container-low"
                      : "hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low"
                  )}
                >
                  <span
                    className={cx(
                      "font-mono text-mono-sm tabular-nums",
                      theme.is_top3
                        ? "text-light-primary dark:text-dark-primary"
                        : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    )}
                    aria-hidden="true"
                  >
                    {String(theme.rank).padStart(2, "0")}
                  </span>
                  <span
                    className={cx(
                      "font-label text-label-lg truncate",
                      theme.is_top3
                        ? "text-light-on-surface dark:text-dark-on-surface"
                        : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    )}
                  >
                    {theme.label}
                  </span>
                  <span className="flex items-center gap-2 justify-end">
                    <span className="font-mono text-mono-sm tabular-nums text-light-on-surface dark:text-dark-on-surface">
                      {theme.review_count}
                    </span>
                    {share !== null && (
                      <span className="w-9 text-right font-mono text-mono-xs tabular-nums text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        {share}%
                      </span>
                    )}
                    <Icon
                      name="chevron_right"
                      className="text-title-md text-light-on-surface-variant dark:text-dark-on-surface-variant opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100 transition-opacity"
                    />
                  </span>
                  <span className="col-start-2 col-span-2 h-1.5 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-low group-hover:bg-light-outline dark:group-hover:bg-dark-outline overflow-hidden">
                    <span
                      className={cx(
                        "block h-full rounded-full transition-[width] duration-surface-enter ease-surface-enter",
                        theme.is_top3
                          ? "bg-light-primary dark:bg-dark-primary"
                          : "bg-light-on-surface-variant/45 dark:bg-dark-on-surface-variant/45"
                      )}
                      style={{ width: `${widthPct}%` }}
                    />
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      )}
    </Panel>
  );
}
