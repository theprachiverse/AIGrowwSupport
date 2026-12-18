---
name: "GrowwAI Support & Feedback Hub"
description: "Executive-grade fintech internal operations design system for GrowwAI, featuring dual light/dark polarity, emerald and indigo semantic accents, and crisp tabular-numeral typography."
---

## Overview

GrowwAI — Support & Product Feedback Hub is an executive-grade internal operations workspace for an Indian retail investment platform (Groww). The design system balances **Minimalism** and **Corporate / Modern** precision: crisp elevated surfaces, subtle 1px hairline borders, generous whitespace, and zero visual clutter. Every surface, badge, and status pill is engineered for rapid triage, compliance clarity, and effortless Light/Dark mode switching.

## Colors

The palette pairs Groww's signature **Emerald Green** (`#00B386` in Light Mode, `#00D09C` in Dark Mode) with **Deep Indigo** (`#4F46E5` / `#818CF8`) for Canonical Reuse and Agentic RAG traces. Semantic statuses use **Soft Amber** (`#F59E0B`) for awaiting approval and PII redaction notices, and **Soft Rose/Crimson** (`#EF4444`) for compliance flags.

- **Primary (Groww Emerald):** Used for primary CTAs, active navigation states, verified citations, and approved statuses.
- **Secondary (Deep Indigo):** Used for Canonical Reuse badges and Agentic RAG trace indicators.
- **Surfaces & Outlines:** Warm alabaster (`#F8FAFC`) and pure white (`#FFFFFF`) in Light Mode; deep obsidian (`#0B1117`) and midnight-slate (`#111922`) in Dark Mode, separated by 1px slate borders.

```yaml
colors:
  groww-emerald: "#00B386"
  groww-emerald-dark: "#00D09C"
  indigo-accent: "#4F46E5"
  indigo-accent-dark: "#818CF8"
  light:
    primary: "#00B386"
    on-primary: "#002116"
    primary-container: "#BCFFE1"
    on-primary-container: "#003828"
    secondary: "#4F46E5"
    on-secondary: "#FFFFFF"
    secondary-container: "#F2EFFF"
    on-secondary-container: "#1D00A5"
    surface: "#F8FAFC"
    surface-container: "#FFFFFF"
    surface-container-low: "#F1F5F9"
    on-surface: "#0F172A"
    on-surface-variant: "#475569"
    outline: "#E2E8F0"
    warning: "#F59E0B"
    on-warning: "#2A1700"
    warning-container: "#FFEEDE"
    on-warning-container: "#653E00"
    error: "#EF4444"
    on-error: "#410004"
    error-container: "#FFEDEB"
    on-error-container: "#930013"
  dark:
    primary: "#00D09C"
    on-primary: "#002116"
    primary-container: "#003828"
    on-primary-container: "#BCFFE1"
    secondary: "#818CF8"
    on-secondary: "#0F0069"
    secondary-container: "#1D00A5"
    on-secondary-container: "#E2DFFF"
    surface: "#0B1117"
    surface-container: "#111922"
    surface-container-low: "#16202B"
    on-surface: "#F1F5F9"
    on-surface-variant: "#94A3B8"
    outline: "#1E293B"
    warning: "#F59E0B"
    on-warning: "#2A1700"
    warning-container: "#472A00"
    on-warning-container: "#FFDDB8"
    error: "#EF4444"
    on-error: "#410004"
    error-container: "#68000A"
    on-error-container: "#FFDAD7"
```

## Typography

A dual-font technical pairing: **Plus Jakarta Sans** for UI, headings, and investor questions with tabular numerals (`tnum`) for KPIs and timestamps, paired with **JetBrains Mono** for citations, payload previews, agent routing traces, and canonical explainer codes (e.g. `CE-2026-W49-01`).

```yaml
typography:
  display-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 32px
    fontWeight: 700
    lineHeight: 40px
    letterSpacing: -0.5px
  display-md-mobile:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 24px
    fontWeight: 700
    lineHeight: 32px
    letterSpacing: -0.25px
  headline-lg:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 22px
    fontWeight: 700
    lineHeight: 28px
    letterSpacing: -0.3px
  headline-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 26px
    letterSpacing: -0.2px
  title-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 22px
    letterSpacing: -0.1px
  body-md:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 13px
    fontWeight: 600
    lineHeight: 18px
    letterSpacing: 0px
  label-sm:
    fontFamily: "Plus Jakarta Sans"
    fontSize: 11px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.2px
  mono-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  mono-xs:
    fontFamily: "JetBrains Mono"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

Desktop-first operations shell at **1440px** with a fixed collapsible **240px** left sidebar and a fluid main workspace constrained cleanly for readability. Uses a strict **4px / 8px** spacing scale so card padding, filter bars, and KPI strips align rhythmically. On smaller viewports (`< 1024px`), the sidebar collapses behind a header toggle and multi-column KPI strips stack cleanly.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 40px
  page-margin: 24px
```

## Elevation & Depth

Hierarchy relies on **tonal surface layering** and **1px low-contrast outlines** (`outline`) rather than heavy drop shadows. Elevated cards (`surface-container`) sit cleanly on the canvas (`surface`), while nested draft boxes and agent trace accordions use `surface-container-low` to create soft layered depth without visual noise. Right-hand inspection drawers use a subtle ambient shadow and crisp 1px left border.

## Shapes

Crisp, modern geometry: **12px** (`md`) for primary queue cards and drawers, **8px** (`DEFAULT`) for buttons, inputs, and nested draft boxes, **6px** (`sm`) for inline code chips, and **full** (`9999px`) for status badges, route pills, and theme switchers.

```yaml
rounded:
  sm: 6px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  full: 9999px
```

## Motion & Micro-interaction

Motion is crisp and understated. Interactive hover, focus, and theme-polarity transitions settle within **120ms** (`state-change`), while expandable queue cards and the right-hand source inspection drawer enter smoothly over **220ms** (`surface-enter`). No decorative loops or pulsing indicators.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 220ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

- **Tone of voice:** Direct, factual, compliance-conscious, and calm. Drafts state verified facts concisely without investment advice or promotional fluff.
- **Capitalisation:** Sentence case for investor questions, drafts, and body copy; Title Case for navigation items, page titles, and action buttons (`Approve Draft`, `Inspect Sources`).
- **Terminology:** Use `Canonical Reuse`, `Agent Routing Note`, `PII Firewall`, and `Approver` consistently.
- **Numbers & Dates:** Tabular numerals (`tabular-nums`) for all counts, percentages, and similarity scores; `DD MMM YYYY` for dates (`05 Dec 2026`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Tabs** → `@components/tabs.html` — `tabs-horizontal`, `tabs-with-icon`
