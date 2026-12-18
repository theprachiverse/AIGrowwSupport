"use client";

/**
 * Shared presentation primitives. They only read the design tokens in tailwind.config.ts,
 * so a screen built from these never hard-codes a colour, radius or font.
 */
import Link from "next/link";
import React from "react";

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

// ---------- Buttons ----------

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
type ButtonSize = "sm" | "md";

const BUTTON_BASE =
  "inline-flex items-center justify-center gap-1.5 rounded font-label text-label-lg whitespace-nowrap transition-colors duration-state-change ease-state-change disabled:opacity-50 disabled:cursor-not-allowed";

const BUTTON_VARIANT: Record<ButtonVariant, string> = {
  primary:
    "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-on-primary-container dark:hover:bg-dark-on-primary-container shadow-card",
  secondary:
    "border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low",
  ghost:
    "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low hover:text-light-on-surface dark:hover:text-dark-on-surface",
  danger:
    "border border-light-error/40 dark:border-dark-error/40 text-light-error dark:text-dark-error hover:bg-light-error-container dark:hover:bg-dark-error-container",
};

const BUTTON_SIZE: Record<ButtonSize, string> = {
  sm: "px-2.5 py-1.5",
  md: "px-3.5 py-2",
};

/** Class string for anything that should look like a button (a <button> or a next/link <Link>). */
export function buttonClass(variant: ButtonVariant = "secondary", size: ButtonSize = "md", extra?: string): string {
  return cx(BUTTON_BASE, BUTTON_VARIANT[variant], BUTTON_SIZE[size], extra);
}

export function Icon({ name, className, filled }: { name: string; className?: string; filled?: boolean }) {
  return (
    <span
      className={cx("material-symbols-outlined", filled && "material-symbols-filled", className ?? "text-title-md")}
      aria-hidden="true"
    >
      {name}
    </span>
  );
}

// ---------- Status ----------

export type Tone = "ok" | "warn" | "bad" | "neutral";

const PILL: Record<Tone, string> = {
  ok: "bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container",
  warn: "bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container",
  bad: "bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container",
  neutral:
    "bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container",
};

const DOT: Record<Tone, string> = {
  ok: "bg-light-primary dark:bg-dark-primary",
  warn: "bg-light-warning dark:bg-dark-warning",
  bad: "bg-light-error dark:bg-dark-error",
  neutral: "bg-light-on-surface-variant dark:bg-dark-on-surface-variant",
};

export function StatusPill({
  tone,
  children,
  dot = true,
  className,
}: {
  tone: Tone;
  children: React.ReactNode;
  dot?: boolean;
  className?: string;
}) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full font-label text-label-sm whitespace-nowrap",
        PILL[tone],
        className
      )}
    >
      {dot && <span className={cx("w-1.5 h-1.5 rounded-full", DOT[tone])} aria-hidden="true" />}
      {children}
    </span>
  );
}

// ---------- Layout ----------

/** Page title block. Sits directly on the canvas, separated from the content by a hairline only. */
export function PageHeader({
  title,
  subtitle,
  status,
  actions,
  maxWidth = "max-w-6xl",
  children,
}: {
  title: string;
  subtitle?: React.ReactNode;
  status?: React.ReactNode;
  actions?: React.ReactNode;
  maxWidth?: string;
  children?: React.ReactNode;
}) {
  return (
    <header className="border-b border-light-outline dark:border-dark-outline px-6 lg:px-gutter-xl pt-7 pb-5">
      <div className={cx(maxWidth, "mx-auto flex flex-col gap-4")}>
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
          <div className="flex flex-col gap-1.5 min-w-0">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
              <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">{title}</h1>
              {status}
            </div>
            {subtitle && (
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {subtitle}
              </p>
            )}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
        </div>
        {children}
      </div>
    </header>
  );
}

/** A white surface with a hairline border. Use sparingly: group related content, do not wrap every item. */
export function Panel({
  title,
  description,
  action,
  children,
  className,
  bodyClassName,
  ariaLabel,
}: {
  title?: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
  ariaLabel?: string;
}) {
  return (
    <section
      aria-label={ariaLabel ?? (typeof title === "string" ? title : undefined)}
      className={cx(
        "rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container shadow-card flex flex-col",
        className
      )}
    >
      {(title || action) && (
        <div className="flex flex-wrap items-start justify-between gap-3 px-5 pt-5 pb-4">
          <div className="flex flex-col gap-0.5 min-w-0">
            {title && (
              <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">{title}</h2>
            )}
            {description && (
              <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {description}
              </p>
            )}
          </div>
          {action}
        </div>
      )}
      <div className={cx("flex-1 min-h-0", bodyClassName ?? "px-5 pb-5")}>{children}</div>
    </section>
  );
}

/** A row of figures in one surface, divided by hairlines (not four separate cards). */
export function StatStrip({ children, label }: { children: React.ReactNode; label: string }) {
  return (
    <dl
      aria-label={label}
      className="grid grid-cols-2 lg:grid-cols-4 rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container shadow-card overflow-hidden [&>*]:border-light-outline dark:[&>*]:border-dark-outline [&>*:nth-child(n+3)]:border-t lg:[&>*:nth-child(n+3)]:border-t-0 [&>*:nth-child(even)]:border-l lg:[&>*:not(:first-child)]:border-l"
    >
      {children}
    </dl>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone = "neutral",
  href,
  loading,
}: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  tone?: "neutral" | "warn";
  href?: string;
  loading?: boolean;
}) {
  const body = (
    <div className="px-5 py-4 flex flex-col gap-1">
      <dt className="font-label text-label-sm uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
        {label}
      </dt>
      <dd
        className={cx(
          "font-headline text-display-md tabular-nums",
          tone === "warn"
            ? "text-light-warning dark:text-dark-warning"
            : "text-light-on-surface dark:text-dark-on-surface"
        )}
      >
        {loading ? <span className="inline-block h-8 w-14 rounded bg-light-surface-container-low dark:bg-dark-surface-container-low animate-pulse" /> : value}
      </dd>
      {hint && (
        <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">{hint}</p>
      )}
    </div>
  );
  return href ? (
    <Link
      href={href}
      className="block transition-colors duration-state-change hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low focus-visible:outline-offset-[-2px]"
    >
      {body}
    </Link>
  ) : (
    <div>{body}</div>
  );
}

// ---------- Feedback states ----------

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      className={cx("rounded bg-light-surface-container-low dark:bg-dark-surface-container-low animate-pulse", className)}
      aria-hidden="true"
    />
  );
}

export function EmptyState({
  icon = "inbox",
  title,
  message,
  action,
}: {
  icon?: string;
  title: string;
  message?: React.ReactNode;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-2 text-center px-6 py-10">
      <Icon name={icon} className="text-display-md text-light-on-surface-variant dark:text-dark-on-surface-variant" />
      <p className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">{title}</p>
      {message && (
        <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-md text-pretty">
          {message}
        </p>
      )}
      {action}
    </div>
  );
}

export function ErrorState({
  title = "Something went wrong",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="rounded-md border border-light-error/30 dark:border-dark-error/30 bg-light-error-container dark:bg-dark-error-container px-5 py-4 flex flex-wrap items-center justify-between gap-3"
    >
      <div className="flex items-start gap-3 min-w-0">
        <Icon name="error" filled className="text-headline-md text-light-error dark:text-dark-error shrink-0" />
        <div className="flex flex-col gap-0.5 min-w-0">
          <p className="font-title text-title-md text-light-on-error-container dark:text-dark-on-error-container">{title}</p>
          <p className="font-body text-body-sm text-light-on-error-container dark:text-dark-on-error-container break-words">
            {message}
          </p>
        </div>
      </div>
      {onRetry && (
        <button type="button" onClick={onRetry} className={buttonClass("secondary", "sm")}>
          <Icon name="refresh" className="text-body-md" />
          Try again
        </button>
      )}
    </div>
  );
}

const NOTICE: Record<"success" | "warning" | "error", { box: string; icon: string }> = {
  success: {
    box: "border-light-primary/30 dark:border-dark-primary/30 bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container",
    icon: "check_circle",
  },
  warning: {
    box: "border-light-warning/30 dark:border-dark-warning/30 bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container",
    icon: "warning",
  },
  error: {
    box: "border-light-error/30 dark:border-dark-error/30 bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container",
    icon: "error",
  },
};

/** Transient result of a user action (upload, queue, ...). Errors are announced assertively. */
export function Notice({
  kind,
  children,
  onDismiss,
}: {
  kind: "success" | "warning" | "error";
  children: React.ReactNode;
  onDismiss?: () => void;
}) {
  return (
    <div
      role={kind === "error" ? "alert" : "status"}
      className={cx("rounded border px-4 py-3 flex items-start justify-between gap-3 text-body-sm", NOTICE[kind].box)}
    >
      <div className="flex items-start gap-2.5 min-w-0">
        <Icon name={NOTICE[kind].icon} filled className="text-title-md shrink-0 mt-px" />
        <span className="break-words">{children}</span>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss"
          className="shrink-0 rounded hover:opacity-70 flex items-center justify-center"
        >
          <Icon name="close" className="text-title-md" />
        </button>
      )}
    </div>
  );
}
