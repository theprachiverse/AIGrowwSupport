"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { signIn, signOut, useSession } from "next-auth/react";
import React, { useEffect, useState } from "react";
import { useTheme } from "@/components/Providers";
import { fetchExplainers, fetchMetrics, isDemoMode } from "@/lib/api";

interface NavCounts {
  pendingQueue: number;
  awaitingApprovals: number;
  publishedExplainers: number;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { theme, setTheme } = useTheme();
  const { data: session } = useSession();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [demoMode, setDemoMode] = useState(true);
  const [counts, setCounts] = useState<NavCounts>({
    pendingQueue: 12,
    awaitingApprovals: 4,
    publishedExplainers: 3,
  });

  useEffect(() => {
    let active = true;
    const loadCounts = async () => {
      try {
        const [demo, metrics, explainers] = await Promise.all([
          isDemoMode(),
          fetchMetrics(),
          fetchExplainers("published"),
        ]);
        if (!active) return;
        setDemoMode(demo);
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
  }, [pathname]);

  const isActive = (prefix: string) =>
    pathname === prefix || pathname.startsWith(`${prefix}/`);

  const navItems = [
    {
      href: "/queue",
      label: "Support queue",
      icon: "inbox",
      active: isActive("/queue"),
      badge: { kind: "numeric" as const, value: counts.pendingQueue },
    },
    {
      href: "/pulse",
      label: "Weekly pulse",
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
        counts.awaitingApprovals > 0
          ? { kind: "warning" as const, value: counts.awaitingApprovals }
          : null,
    },
    {
      href: "/explainers",
      label: "Explainers",
      icon: "auto_stories",
      active: isActive("/explainers"),
      badge: { kind: "numeric" as const, value: counts.publishedExplainers },
    },
    {
      href: "/sources",
      label: "Sources",
      icon: "folder_check",
      active: isActive("/sources"),
      badge: null,
    },
  ];

  const userName = session?.user?.name || (demoMode ? "Demo reviewer" : "Signed out");
  const userRole = session?.user?.role === "support" ? "Support" : "Approver";
  const initials = userName
    .split(" ")
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const renderSidebarInner = (isMobileDrawer = false) => {
    const hideLabels = collapsed && !isMobileDrawer;
    const ghostBtn =
      "w-7 h-7 rounded-sm flex items-center justify-center text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low transition-colors duration-state-change ease-state-change shrink-0";

    return (
      <>
        <div>
          {/* Masthead */}
          <div className="px-4 pt-5 pb-4 flex items-start justify-between gap-2">
            <Link href="/queue" className="flex items-center gap-3 min-w-0 group">
              <span
                className="w-9 h-9 shrink-0 rounded-[7px] bg-light-primary dark:bg-dark-primary flex items-center justify-center -rotate-3 group-hover:rotate-0 transition-transform duration-surface-enter ease-surface-enter shadow-stamp dark:shadow-stamp-dark"
                aria-hidden="true"
              >
                <svg viewBox="0 0 32 32" className="w-6 h-6 text-light-on-primary dark:text-dark-on-primary" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M16 27V14" />
                  <path d="M16 17c0-5.2 3.1-8.4 9.2-8.4 0 6.1-3.2 9.3-9.2 8.4Z" />
                  <path d="M16 21c0-4.2-2.6-6.8-8.2-6.8 0 5.2 2.6 7.8 8.2 6.8Z" />
                </svg>
              </span>
              {!hideLabels && (
                <span className="flex flex-col min-w-0 leading-none">
                  <span className="font-display text-[22px] font-semibold tracking-tight text-light-on-surface dark:text-dark-on-surface">
                    Groww<em className="not-italic font-normal italic text-light-secondary dark:text-dark-secondary">AI</em>
                  </span>
                  <span className="mt-1 font-label text-[11px] tracking-wide text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                    the support desk
                  </span>
                </span>
              )}
            </Link>

            {isMobileDrawer ? (
              <button type="button" aria-label="Close navigation menu" onClick={() => setMobileOpen(false)} className={ghostBtn}>
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">close</span>
              </button>
            ) : (
              <button
                type="button"
                aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
                onClick={() => setCollapsed((c) => !c)}
                className={ghostBtn}
              >
                <span className="material-symbols-outlined text-title-md" aria-hidden="true">
                  {collapsed ? "dock_to_right" : "dock_to_left"}
                </span>
              </button>
            )}
          </div>

          {/* Ledger index: numbered entries instead of an icon column */}
          <nav aria-label="Main navigation" className="px-3 pb-3 flex flex-col">
            {!hideLabels && (
              <span className="px-3 pb-2 font-mono text-[10px] uppercase tracking-[0.18em] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Today&apos;s desk
              </span>
            )}
            {navItems.map((item, i) => (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileOpen(false)}
                title={hideLabels ? item.label : undefined}
                aria-current={item.active ? "page" : undefined}
                className={`group relative flex items-baseline gap-3 px-3 py-2.5 border-t border-dashed border-light-outline dark:border-dark-outline transition-colors duration-state-change ease-state-change ${
                  item.active
                    ? "text-light-on-surface dark:text-dark-on-surface bg-light-primary-container/70 dark:bg-dark-primary-container/60"
                    : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface hover:bg-light-surface-container-low/70 dark:hover:bg-dark-surface-container-low/70"
                }`}
              >
                {item.active && (
                  <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r bg-light-secondary dark:bg-dark-secondary" aria-hidden="true" />
                )}
                <span className="font-mono text-[11px] tabular-nums text-light-secondary dark:text-dark-secondary shrink-0">
                  {String(i + 1).padStart(2, "0")}
                </span>
                {!hideLabels && (
                  <span className={`font-label text-[14px] truncate flex-1 ${item.active ? "font-semibold" : "font-medium"}`}>
                    {item.label}
                  </span>
                )}
                {!hideLabels && item.badge && (
                  <span
                    className={`font-mono text-[11px] tabular-nums shrink-0 ${
                      item.badge.kind === "warning"
                        ? "text-light-on-warning-container dark:text-dark-warning"
                        : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    }`}
                    aria-label={`${item.badge.value} waiting`}
                  >
                    {item.badge.kind === "warning" && <span className="inline-block w-1.5 h-1.5 mr-1 rounded-full bg-light-warning dark:bg-dark-warning align-middle" aria-hidden="true" />}
                    {item.badge.value}
                  </span>
                )}
              </Link>
            ))}
          </nav>
        </div>

        {/* Bottom: day/night, the firewall stamp, who is signed in */}
        <div className="p-3 flex flex-col gap-3">
          <div
            role="group"
            aria-label="Colour theme"
            className={`grid ${hideLabels ? "grid-cols-1" : "grid-cols-2"} border border-light-outline dark:border-dark-outline rounded-sm overflow-hidden`}
          >
            {(["light", "dark"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                aria-pressed={theme === mode}
                onClick={() => setTheme(mode)}
                className={`flex items-center justify-center gap-1.5 py-1.5 px-2 font-label text-[12px] transition-colors duration-state-change ease-state-change ${
                  theme === mode
                    ? "bg-light-on-surface text-light-surface dark:bg-dark-on-surface dark:text-dark-surface"
                    : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container-low"
                }`}
              >
                <span className="material-symbols-outlined text-body-md" aria-hidden="true">
                  {mode === "light" ? "light_mode" : "dark_mode"}
                </span>
                {!hideLabels && <span>{mode === "light" ? "Day" : "Night"}</span>}
              </button>
            ))}
          </div>

          <div className="flex justify-center py-1" title="Every message is scrubbed of personal data before it reaches a model">
            <span className="stamp text-light-primary dark:text-dark-primary">
              {hideLabels ? "PII" : "PII firewall on"}
            </span>
          </div>

          <div className="flex items-center justify-between gap-2 pt-3 border-t border-dashed border-light-outline dark:border-dark-outline">
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="w-8 h-8 rounded-[5px] bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-secondary-container dark:text-dark-on-secondary-container flex items-center justify-center font-display text-[14px] font-semibold shrink-0">
                {initials}
              </span>
              {!hideLabels && (
                <span className="flex flex-col min-w-0">
                  <span className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface truncate">{userName}</span>
                  <span className="font-label text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                    {userRole}
                    {demoMode ? " · demo data" : ""}
                  </span>
                </span>
              )}
            </div>
            {!hideLabels && (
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
      {/* Desktop Sidebar */}
      <aside
        className={`hidden lg:flex ${
          collapsed ? "w-16" : "w-64"
        } shrink-0 sticky top-0 h-screen border-r-2 border-light-on-surface/80 dark:border-dark-on-surface/40 bg-light-surface-container/90 dark:bg-dark-surface-container/90 flex-col justify-between transition-all duration-state-change ease-state-change`}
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
          <aside className="relative z-10 w-64 max-w-[80vw] h-full border-r border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container flex flex-col justify-between">
            {renderSidebarInner(true)}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Mobile Top Bar (< 1024px) */}
        <div className="lg:hidden flex items-center justify-between px-4 py-3 border-b border-light-outline dark:border-dark-outline bg-light-surface-container dark:bg-dark-surface-container">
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
            <span className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
              GrowwAI
            </span>
          </div>
          <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container font-label text-label-sm">
            <span className="material-symbols-outlined material-symbols-filled text-body-sm" aria-hidden="true">
              verified_user
            </span>
            PII Active
          </span>
        </div>

        {demoMode && (
          <div
            role="status"
            className="mx-4 mt-3 rounded-sm border border-amber-400 bg-amber-50 px-3 py-2 font-label text-label-lg text-amber-900"
          >
            Demo data: you are not signed in to the live system, so nothing you do here is saved or sent. Sign in with Google
            to see real questions, runs and approvals.
          </div>
        )}
        {children}
      </div>
    </div>
  );
}
