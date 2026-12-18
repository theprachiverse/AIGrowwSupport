"use client";

import React from "react";
import type { WeeklyTheme } from "@/lib/types";

interface ThemeBarChartProps {
  themes: WeeklyTheme[];
  selectedThemeId: number | null;
  totalReviews: number;
  onSelectTheme: (theme: WeeklyTheme) => void;
}

export function ThemeBarChart({
  themes,
  selectedThemeId,
  totalReviews,
  onSelectTheme,
}: ThemeBarChartProps) {
  const maxCount = Math.max(1, ...themes.map((t) => t.review_count));

  return (
    <section
      aria-label="Play Store Review Themes"
      className="lg:col-span-7 h-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container shadow-card p-5 flex flex-col justify-between gap-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-0.5">
          <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
            Play Store Review Themes
          </h2>
          <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            {totalReviews} Reviews Analysed
          </p>
        </div>
        <span className="font-label text-label-sm text-light-on-primary-container dark:text-dark-on-primary-container">
          Click any theme to view traced reviews →
        </span>
      </div>

      <div className="flex flex-col gap-2.5">
        {themes.map((theme) => {
          const widthPct = Math.max(10, Math.round((theme.review_count / maxCount) * 100));
          const isSelected = selectedThemeId === theme.id;

          const badgeClass =
            theme.rank === 2
              ? "px-2 py-0.5 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container font-label text-label-sm"
              : "px-2 py-0.5 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-label text-label-sm";

          const barClass = theme.is_top3
            ? theme.rank === 2
              ? "h-full rounded-full bg-light-secondary dark:bg-dark-secondary transition-all duration-surface-enter"
              : "h-full rounded-full bg-light-primary dark:bg-dark-primary transition-all duration-surface-enter"
            : "h-full rounded-full bg-light-on-surface-variant dark:bg-dark-on-surface-variant opacity-40 transition-all duration-surface-enter";

          return (
            <button
              key={theme.id}
              type="button"
              onClick={() => onSelectTheme(theme)}
              className={`group text-left flex flex-col gap-1.5 p-2.5 -mx-2.5 rounded transition-colors duration-state-change ease-state-change ${
                isSelected
                  ? "bg-light-surface-container-low dark:bg-dark-surface-container-low ring-1 ring-light-outline dark:ring-dark-outline"
                  : "hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <span
                    className={`font-label text-label-lg truncate ${
                      theme.is_top3
                        ? "text-light-on-surface dark:text-dark-on-surface"
                        : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    }`}
                  >
                    {theme.label}
                  </span>
                  {theme.is_top3 && <span className={badgeClass}>Top #{theme.rank}</span>}
                </div>
                <span
                  className={`font-mono text-mono-xs tabular-nums shrink-0 ${
                    theme.is_top3
                      ? "text-light-on-surface dark:text-dark-on-surface"
                      : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  }`}
                >
                  {theme.review_count} reviews
                </span>
              </div>
              <div className="w-full h-2.5 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-low overflow-hidden">
                <div className={barClass} style={{ width: `${widthPct}%` }} />
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
