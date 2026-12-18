"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { signIn, signOut, useSession } from "next-auth/react";
import React, { useEffect, useState } from "react";
import { useTheme } from "@/components/Providers";
import { buttonClass } from "@/components/ui";
import { DEMO_MODE, LOCAL_DEV_AUTH, fetchExplainers, fetchMetrics } from "@/lib/api";
import { useMe } from "@/lib/useMe";

interface NavCounts {
  pendingQueue: number;
  awaitingApprovals: number;
  publishedExplainers: number;
}

function BrandMark() {
  return (
    <span
      className="w-7 h-7 rounded-[8px] bg-light-primary dark:bg-dark-primary flex items-center justify-center shrink-0"
      aria-hidden="true"
    >
      <svg
        className="w-3.5 h-3.5 text-light-on-primary dark:text-dark-on-primary"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6L5.6 18.4" />
      </svg>
    </span>
  );
}

/** Shown instead of the workspace when nobody is signed in (or the Google session could not be renewed). */
function SignInGate({ expired }: { expired: boolean }) {
  return (
    <main className="flex-1 flex items-center justify-center px-6 py-16">
      <div className="max-w-md w-full rounded-md border border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container p-10 shadow-card flex flex-col items-center gap-6 text-center">
        <BrandMark />
        <div className="flex flex-col gap-1.5">
          <h1 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
            {expired ? "Your session has expired" : "Sign in to GrowwAI"}
          </h1>
          <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {expired
              ? "Google could not renew your sign-in. Sign in again to continue; your saved work is preserved."
              : "Use an allow-listed Google account to access the support queue, weekly pulse runs, and approval gate."}
          </p>
        </div>
        <button
          type="button"
          onClick={() => signIn("google")}
          className={buttonClass("primary")}
        >
          <span className="material-symbols-outlined text-title-md" aria-hidden="true">
            login
          </span>
          <span>Sign in with Google</span>
        </button>
      </div>
    </main>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { theme, setTheme } = useTheme();
  const { data: session, status } = useSession();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [demoBannerDismissed, setDemoBannerDismissed] = useState(false);
  const [counts, setCounts] = useState<NavCounts | null>(null);

  const expired = session?.error === "RefreshTokenError";
  const noLogin = DEMO_MODE || LOCAL_DEV_AUTH;
  const signedIn = noLogin || (status === "authenticated" && !expired);
  const me = useMe(signedIn);

  useEffect(() => {
    if (!signedIn) return;
    let active = true;
    const loadCounts = async () => {
      try {
        const [metrics, explainers] = await Promise.all([fetchMetrics(), fetchExplainers("published")]);
        if (!active) return;
        const pendingQueue =
          (metrics.drafts["ready"] ?? 0) +
          (metrics.drafts["flagged"] ?? 0) +
          (metrics.jobs["queued"] ?? 0);
        const awaitingApprovals = metrics.actions["awaiting_approval"] ?? 0;
        setCounts({
          pendingQueue,
          awaitingApprovals,
          publishedExplainers: explainers.length,
        });
      } catch {
        // Keep last known counts if metrics endpoint is temporarily unreachable
      }
    };
    loadCounts();
    const id = setInterval(loadCounts, 15_000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [pathname, signedIn]);

  const isActive = (prefix: string) =>
    pathname === prefix || pathname.startsWith(`${prefix}/`);

  const pulseItems = [
    {
      href: "/pulse",
      label: "Weekly Pulse",
      icon: "monitoring",
      active: isActive("/pulse"),
      badge: null,
    },
    {
      href: "/approvals",
      label: "Approvals",
      icon: "task_alt",
      active: isActive("/approvals"),
      badge:
        counts && counts.awaitingApprovals > 0
          ? { kind: "warning" as const, value: counts.awaitingApprovals }
          : null,
    },
  ];
  const supportItems = [
    {
      href: "/queue",
      label: "Support Queue",
      icon: "inbox",
      active: isActive("/queue"),
      badge: counts ? { kind: "numeric" as const, value: counts.pendingQueue } : null,
    },
    {
      href: "/explainers",
      label: "Canonical Explainers",
      icon: "auto_stories",
      active: isActive("/explainers"),
      badge: counts ? { kind: "numeric" as const, value: counts.publishedExplainers } : null,
    },
    {
      href: "/sources",
      label: "Sources",
      icon: "folder_check",
      active: isActive("/sources"),
      badge: null,
    },
  ];
  const navGroups = [
    { label: "Product Pulse", items: pulseItems },
    { label: "Support", items: supportItems },
  ];

  // Generic on purpose: "Hi, User" until a real Google account is signed in, then the first name only.
  const firstName = session?.user?.name?.trim().split(/\s+/)[0];
  const greeting = !noLogin && status !== "authenticated" ? "Signed out" : `Hi, ${firstName || "User"}`;
  const userRole = me
    ? me.role === "approver"
      ? "Approver"
      : "Support"
    : DEMO_MODE
      ? "Approver"
      : "";

  const renderSidebarInner = (isMobileDrawer = false) => {
    const hideLabels = collapsed && !isMobileDrawer;
    const ghostBtn =
      "w-7 h-7 rounded flex items-center justify-center text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low hover:text-light-on-surface dark:hover:text-dark-on-surface transition-colors duration-state-change ease-state-change shrink-0";

    return (
      <>
        <div>
          {/* Brand Header */}
          <div className="px-4 h-14 flex items-center justify-between gap-2">
            <Link
              href="/queue"
              onClick={() => setMobileOpen(false)}
              className={`flex items-center gap-2.5 min-w-0 rounded ${hideLabels ? "mx-auto" : ""}`}
            >
              <BrandMark />
              {!hideLabels && (
                <div className="flex flex-col min-w-0">
                  <span className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface leading-tight">
                    GrowwAI
                  </span>
                  <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                    Support &amp; Feedback Hub
                  </span>
                </div>
              )}
            </Link>

            {isMobileDrawer ? (
              <button
                type="button"
                aria-label="Close navigation menu"
                onClick={() => setMobileOpen(false)}
                className={ghostBtn}
              >
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                  close
                </span>
              </button>
            ) : (
              !hideLabels && (
                <button
                  type="button"
                  aria-label="Collapse sidebar"
                  onClick={() => setCollapsed(true)}
                  className={ghostBtn}
                >
                  <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                    dock_to_left
                  </span>
                </button>
              )
            )}
          </div>

          {hideLabels && (
            <div className="px-3 pt-3 flex justify-center">
              <button
                type="button"
                aria-label="Expand sidebar"
                onClick={() => setCollapsed(false)}
                className={ghostBtn}
              >
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                  dock_to_right
                </span>
              </button>
            </div>
          )}

          {/* Primary Navigation */}
          <nav aria-label="Main navigation" className="px-3 pt-2 flex flex-col gap-5">
            {navGroups.map((group) => (
              <div key={group.label} className="flex flex-col gap-0.5">
                {hideLabels ? (
                  <div className="mx-2 mb-1 h-px bg-light-outline dark:bg-dark-outline" aria-hidden="true" />
                ) : (
                  <span className="px-3 pb-1 font-label text-label-sm uppercase tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    {group.label}
                  </span>
                )}
                {group.items.map((item) => (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileOpen(false)}
                    title={hideLabels ? item.label : undefined}
                    aria-label={hideLabels ? item.label : undefined}
                    aria-current={item.active ? "page" : undefined}
                    className={`relative flex items-center ${
                      hideLabels ? "justify-center px-2" : "justify-between px-3"
                    } gap-2.5 py-1.5 rounded transition-colors duration-state-change ease-state-change ${
                      item.active
                        ? "bg-light-surface-container-low dark:bg-dark-surface-container-low text-light-on-surface dark:text-dark-on-surface"
                        : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-low/70 dark:hover:bg-dark-surface-container-low/70 hover:text-light-on-surface dark:hover:text-dark-on-surface"
                    }`}
                  >
                    {item.active && (
                      <span
                        className="absolute left-0 top-1.5 bottom-1.5 w-0.5 rounded-full bg-light-primary dark:bg-dark-primary"
                        aria-hidden="true"
                      />
                    )}
                    <span className="flex items-center gap-2.5 min-w-0">
                      <span
                        className={`material-symbols-outlined text-headline-md shrink-0 ${
                          item.active ? "text-light-primary dark:text-dark-primary" : ""
                        }`}
                        aria-hidden="true"
                      >
                        {item.icon}
                      </span>
                      {!hideLabels && (
                        <span className={`font-label text-label-lg truncate ${item.active ? "font-semibold" : ""}`}>
                          {item.label}
                        </span>
                      )}
                    </span>

                    {!hideLabels && item.badge && (
                      <span
                        className={`inline-flex items-center gap-1.5 font-label text-label-sm tabular-nums shrink-0 ${
                          item.badge.kind === "warning"
                            ? "px-1.5 py-0.5 rounded-full bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container"
                            : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                        }`}
                        aria-label={`${item.badge.value} items`}
                      >
                        {item.badge.kind === "warning" && (
                          <span
                            className="w-1.5 h-1.5 rounded-full bg-light-warning dark:bg-dark-warning"
                            aria-hidden="true"
                          />
                        )}
                        <span>{item.badge.value}</span>
                      </span>
                    )}
                  </Link>
                ))}
              </div>
            ))}
          </nav>
        </div>

        {/* Sidebar Bottom Section */}
        <div className="p-3 border-t border-light-outline dark:border-dark-outline flex flex-col gap-2">
          {/* PII firewall status: informational, so it reads as a status line rather than a call to action */}
          <div
            title="Every message is scrubbed of personal data (PAN, Aadhaar, phone, email) before reaching an LLM"
            className={`flex items-center ${hideLabels ? "justify-center" : "px-2"} gap-2 py-1 text-light-on-surface-variant dark:text-dark-on-surface-variant`}
          >
            <span className="relative flex w-2 h-2 shrink-0" aria-hidden="true">
              <span className="w-2 h-2 rounded-full bg-light-primary dark:bg-dark-primary" />
            </span>
            {hideLabels ? (
              <span className="sr-only">PII Firewall: Active</span>
            ) : (
              <span className="font-label text-label-sm truncate">PII Firewall: Active</span>
            )}
          </div>

          {/* Light/Dark mode */}
          <div
            role="group"
            aria-label="Theme polarity"
            className={`grid ${
              hideLabels ? "grid-cols-1" : "grid-cols-2"
            } p-0.5 rounded border border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low gap-0.5`}
          >
            {(["light", "dark"] as const).map((mode) => {
              const selected = theme === mode;
              return (
                <button
                  key={mode}
                  type="button"
                  aria-pressed={selected}
                  aria-label={mode === "light" ? "Light mode" : "Dark mode"}
                  title={mode === "light" ? "Light mode" : "Dark mode"}
                  onClick={() => setTheme(mode)}
                  className={`flex items-center justify-center gap-1.5 py-1 px-2 rounded-[8px] font-label text-label-sm transition-colors duration-state-change ease-state-change ${
                    selected
                      ? "bg-light-surface-container dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface shadow-card"
                      : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
                  }`}
                >
                  <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                    {mode === "light" ? "light_mode" : "dark_mode"}
                  </span>
                  {!hideLabels && <span>{mode === "light" ? "Light" : "Dark"}</span>}
                </button>
              );
            })}
          </div>

          {/* Signed-in User */}
          <div
            className={`flex items-center ${
              hideLabels ? "justify-center px-0" : "justify-between px-2"
            } gap-2 pt-2 border-t border-light-outline dark:border-dark-outline`}
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-7 h-7 rounded-full bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container flex items-center justify-center shrink-0">
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                  person
                </span>
              </div>
              {!hideLabels && (
                <div className="flex flex-col min-w-0">
                  <span className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface truncate">
                    {greeting}
                  </span>
                  <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                    {userRole}
                  </span>
                </div>
              )}
            </div>
            {!hideLabels && !noLogin && (
              <button
                type="button"
                onClick={() => (session ? signOut() : signIn("google"))}
                title={session ? "Sign out" : "Sign in with Google"}
                aria-label={session ? "Sign out" : "Sign in with Google"}
                className={ghostBtn}
              >
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                  {session ? "logout" : "login"}
                </span>
              </button>
            )}
          </div>
        </div>
      </>
    );
  };

  return (
    <div className="min-h-screen flex bg-light-surface dark:bg-dark-surface">
      {/* Desktop Sidebar (240px / 68px collapsed) */}
      <aside
        className={`hidden lg:flex ${
          collapsed ? "w-[68px]" : "w-60"
        } shrink-0 sticky top-0 h-screen border-r border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface flex-col justify-between transition-all duration-state-change ease-state-change`}
      >
        {renderSidebarInner(false)}
      </aside>

      {/* Mobile Drawer Overlay */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/40"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-64 max-w-[80vw] h-full border-r border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface flex flex-col justify-between shadow-xl">
            {renderSidebarInner(true)}
          </aside>
        </div>
      )}

      {/* Main Workspace */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Mobile Top Bar (< 1024px) */}
        <div className="lg:hidden flex items-center justify-between px-4 py-3 border-b border-light-outline dark:border-dark-outline bg-light-surface dark:bg-dark-surface">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setMobileOpen(true)}
              className="w-8 h-8 rounded border border-light-outline dark:border-dark-outline flex items-center justify-center text-light-on-surface dark:text-dark-on-surface"
            >
              <span className="material-symbols-outlined text-headline-md" aria-hidden="true">
                menu
              </span>
            </button>
            <span className="font-title text-title-md font-bold text-light-on-surface dark:text-dark-on-surface">
              GrowwAI
            </span>
          </div>
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-label text-label-sm">
            <span
              className="material-symbols-outlined material-symbols-filled text-body-sm text-light-primary dark:text-dark-primary"
              aria-hidden="true"
            >
              verified_user
            </span>
            PII Active
          </span>
        </div>

        {/* Subtle Sandbox / Demo Mode Notice */}
        {DEMO_MODE && !demoBannerDismissed && (
          <div
            role="status"
            className="border-b border-light-outline dark:border-dark-outline bg-light-surface-container-low dark:bg-dark-surface-container-low px-6 py-2 flex items-center justify-between gap-3 text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
          >
            <div className="flex items-center gap-2 min-w-0">
              <span className="inline-flex items-center px-2 py-0.5 rounded-full bg-light-warning-container dark:bg-dark-warning-container text-light-on-warning-container dark:text-dark-on-warning-container font-label text-label-sm shrink-0">
                Sandbox Preview
              </span>
              <span className="truncate">
                Interactive demo dataset active — changes are simulated locally in this session.
              </span>
            </div>
            <button
              type="button"
              onClick={() => setDemoBannerDismissed(true)}
              aria-label="Dismiss sandbox banner"
              className="w-6 h-6 rounded flex items-center justify-center hover:bg-light-surface-container dark:hover:bg-dark-surface-container shrink-0"
            >
              <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                close
              </span>
            </button>
          </div>
        )}

        {signedIn ? (
          children
        ) : status === "loading" ? (
          <div className="flex-1 flex items-center justify-center p-8">
            <div className="flex items-center gap-3 text-light-on-surface-variant dark:text-dark-on-surface-variant font-body text-body-sm">
              <span className="w-4 h-4 rounded-full border-2 border-light-primary dark:border-dark-primary border-t-transparent animate-spin" />
              <span>Verifying session…</span>
            </div>
          </div>
        ) : (
          <SignInGate expired={expired} />
        )}
      </div>
    </div>
  );
}
