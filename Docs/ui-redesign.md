# UI redesign of the Streamlit app (2026-12-19)

Why: the hosted Streamlit app looked generic ("default Streamlit with a green theme") next to the Next.js app it replaced. This records what was found in the repository, the architecture decision, what was built, and how it was checked. Everything below was verified in the code or in a browser, not assumed.

## 1. What the repository actually contains

| Claim in the brief | What the code shows |
|---|---|
| Previous version is React/Vite on `localhost:3000` | It is **Next.js 14 (App Router) + Tailwind**, started with `next dev` (port 3000). There is no Vite anywhere in the history (`git log -S"vite"` only hits unrelated text). It is still in `frontend/` and still builds. |
| Dark navy / cyan identity | **No commit has a navy/cyan palette.** Palette history: `0255f5d` cream + forest green, `05b6a80`/`9e947ff` slate + emerald `#00B386`/`#00D09C` with indigo (the Stitch design in `stitch_growwai_support_hub/`, whose dark mode is obsidian `#0B1117` / `#111922`), `996dda2`+ warm off-white + emerald `#047857`, dark `#0E1110`. The nearest thing to navy + turquoise is the Stitch dark polarity. The brief's navy/cyan was therefore taken as the design direction and implemented as new tokens (one block in `assets/gw.css`; swap two lines to change the accent). |
| Light/dark toggle | Present in the Next.js sidebar (`AppShell.tsx`, persisted in `localStorage`). **Absent from Streamlit** (`.streamlit/config.toml` had `base = "light"` only). |
| Notification badges | Next.js: amber dot pill for awaiting approvals, plain counts for queue/explainers. Streamlit: the count was pasted into the page title, "Support Queue (10)". |

## 2. Old vs current vs now

| Area | Next.js (reference) | Streamlit before | Streamlit now |
|---|---|---|---|
| Shell | custom sidebar: brand, grouped nav, count badges, PII-firewall status, Light/Dark switch, user chip, collapse, mobile drawer | native nav, text counts, "Hi, X" block, no theme switch | custom sidebar with the same blocks; badges via generated CSS; switch is instant (no rerun); collapse and mobile drawer are Streamlit's own (the expand button was being hidden by the CSS, found and fixed) |
| KPIs | one divided strip of 4 figures with hints ("Top 3 cover 79%", "short reviews excluded") | four cards with **emoji icons** | one strip, same hints, no emoji |
| Review themes | ranked bars, rank, share %, click to trace the reviews in a drawer | bars + one expander per theme (all fetched on every run) | ranked bars with count and share, **Trace** opens a dialog (fetched on demand) |
| Repeated questions | bars + linked explainer + its publish status | text rows | bars + explainer code + status chip |
| Report preview | document layout (title, period, words/250, lead, top themes, confusion with evidence chips, quotes, actions, raw toggle) | markdown dump | same document layout and raw toggle |
| Approval panel on the pulse | action list with status pills + "Review & decide" | one chip + link | action list with status chips + link |
| Run header | status badge, week and date range, revision, approval summary | missing | restored |
| Queue card | route + code chip, relative time, "Verified ... match", copy, citation chip, `n/3 sentences · 1/1 citation · PII clean`, Edit / Reject / Approve | partial | restored except Copy (Streamlit cannot write to the clipboard without a custom component; the text is selectable) |
| CSV upload (Play Store reviews) | button on the pulse header | **removed** in `dca6dfd` | **restored** as an optional "Upload CSV" popover next to Run (`POST /weekly-runs/upload`, unchanged). Run weekly loop still reads the Play Store by itself. |
| Import questions CSV | button | expander | popover |
| Sources | table + drawer | `st.dataframe` (canvas, cannot follow a theme) | HTML table with chips; no canvas widgets anywhere |
| Sign-in | Google | access code / Google card | same logic, card now contains the form |
| Direct URL `/queue` | works | shows a "Page not found" dialog (the default page is served at `/`) | unchanged, by Streamlit's design: the queue is at `/`; every link in the app points there |

Nothing was removed and no operation was replaced by a placeholder: every button still calls the same API through `core.api()`.

## 3. Architecture decision

Options investigated:

1. **Keep the Next.js frontend, host the Python backend somewhere.** The frontend needs an HTTP API. The Streamlit app calls FastAPI *in-process* (`TestClient`), so it exposes none. No free no-card host exists for a separate backend (see `Docs/deploy.md`).
2. **Serve FastAPI from the Streamlit process** (`st.App(..., routes=[...])`). Verified locally in this session: a custom route next to the Streamlit app answers (`/api/ping` returned JSON, `/` still served the app). **Not verified on Community Cloud**, whose proxy and 12-hour sleep may not pass such routes, and it would add CORS, Google ID-token sign-in and a second deployment (Vercel) to keep in sync. Left as a later experiment.
3. **Run the React build inside Streamlit** (custom component v2). Possible, but every call would need a bridge through Streamlit's script rerun, NextAuth cannot run there, and it would fork the UI code in two places.
4. **Streamlit only, with an owned design system.** Chosen.

Recommendation: **option 4**. It keeps the one deployable (Community Cloud, no card, one link), keeps the backend untouched (`git diff backend/` is empty), and keeps `frontend/` intact for the day a backend host exists. The risk of "default Streamlit with cosmetic CSS" is handled by not using Streamlit's look at all: it supplies inputs, buttons, tabs and the session; layout, navigation, cards, tables, charts and both themes are ours.

## 4. How it works

```
streamlit_app/
  assets/gw.css     tokens per theme (:root = dark navy+cyan, html[data-gw="light"]), components, widget overrides
  assets/gw.js      theme switch: sets data-gw on <html>, saved in localStorage "growwai-theme" (same key as the Next.js app)
  static/fonts/     Inter and JetBrains Mono (latin, variable woff2), served by Streamlit static serving
  theme.py          markup helpers (stats strip, panels, chips, rank rows, quotes, tables, sidebar blocks); every string escaped
  app.py            hidden native navigation + custom sticky top bar (brand, page links, badges, firewall status, theme switch, account menu with sign out)
  views/            the five screens, same API calls as before
.streamlit/config.toml   base dark navy theme (first paint) + enableStaticServing
```

Things learned the hard way (each is now a test or a comment):

- `st.html` runs `<script>` when `unsafe_allow_javascript=True`, but **strips inline `<svg>` and `onclick`**: the brand mark is a CSS background image and the switch uses one delegated listener.
- `st.html` sanitises with DOMPurify: **an angle bracket anywhere in the CSS, even in a comment, drops the whole stylesheet** (it turned every page into unstyled text). `test_stylesheet_is_safe_to_send_through_st_html` guards it.
- `st.html("")` raises. With no pending work the badge stylesheet is empty, so a fresh install would have crashed on first load; found by the headless test and guarded.
- Streamlit 1.68 no longer exposes `data-baseweb` attributes; inputs are styled by structure (`div:has(> input)`), dialogs/popovers by their portal selectors.
- (Superseded 2026-12-20: the sidebar is gone, so the Streamlit header and its sidebar button are hidden. Navigation is the top bar.)
- Streamlit sets `aria-current` only on sidebar navigation links, and wraps each keyed container in a flex wrapper that shares the width equally: the top bar sizes those wrappers to their content and marks the current page from Python.
- `st.components.v1.html` is deprecated; the email preview goes through `theme.email_frame()` with a fallback to `st.iframe`. `requirements.txt` now pins `streamlit>=1.68,<2`.

Limits that remain:

- On first paint the page is dark for a moment before `gw.js` applies a saved light theme (Streamlit gives no earlier hook).
- Fonts rely on Streamlit static serving (`enableStaticServing`); verified locally (HTTP 200 for both files), **not yet on Community Cloud**. If it is blocked the app falls back to the system font and keeps working.
- The Copy button on a draft is not restored (see table).

## 5. Verification (run on 2026-12-19, Windows, Chrome, Streamlit 1.68)

- `cd backend && GMAIL_SEND_ENABLED=false uv run pytest ../streamlit_app/tests`: 52 passed (14 page/design tests + 38 label tests). New: palette contrast (WCAG AA for text on every surface, both themes), the stylesheet-safety guard, token parity between themes, badge CSS, escaping of every helper, the CSV uploader still present.
- `node e2e/streamlit-ui.mjs` (no LLM; empty database, or `E2E_URL=...` for a server with data): 25 passed on an empty database, 26 against a database with a real week. Covers every page in both themes (legible text, sidebar follows the theme), the switch and its persistence across reload, font loading, the CSV popover, the theme-trace dialog, no horizontal scroll and a reachable sidebar at 390 px, no page errors.
- `node e2e/streamlit.mjs` (live LLM, MCP mock): updated to the new labels; result recorded in `Docs/status.md`.
- Screenshots of both themes: `logs/e2e-st-ui/` (git-ignored).

Colour contrast was computed, not eyeballed: the faint text token was 3.4 to 4.3 : 1 in the first draft and was darkened until every text pair is at least 4.5 : 1.

## 5b. Second pass (2026-12-19, later): fewer boxes, display names, real tab styling

Trigger: review of the first redesign as "still box-heavy" and a request for readable names with no backend identifiers on screen.

**Structure.** The first version framed everything (a strip, a panel per section, a card per item, a box inside the card, a box per expander). Now only things that are boxes by nature are boxed: inputs and buttons, alerts, the sign-in card, and the generated report (the one document-like surface). Everything else is open: stat strips are a hairline band, sections have a heading with a rule, queue/approval/explainer items are rows divided by a hairline, the reply draft is a quote with a coloured rule (green verified, amber flagged), expanders are text toggles, status filters are underline tabs, tables have no frame.

**Display names (`streamlit_app/labels.py`).** One module turns backend identifiers into words: routes (`FACTUAL_LOOKUP` -> Factual Lookup), statuses (`awaiting_approval` -> Awaiting approval), approval actions, reviewer flags (`user_asked_for_advice` -> User asked for advice), approval checks (`pulse_max_words(250)` -> Pulse within 250 words), weekly-loop steps, source kinds, and the privacy firewall's `[REDACTED_PAN]` (-> [PAN removed]). `labels.trace()` parses the backend's routing note into Route / Agents / Why / Retrieval / Review rows (chunk ids become "Kotak, Exit load in mutual funds (passage 3)", rule references become "advice, rule 1"). An identifier with no entry is still humanised, never shown raw. Nothing in the backend, the database or any API payload changed; names such as Agent Routing Trace and Inspect Sources are the ones from the brief. Enforced by `tests/test_labels.py` (it reads the backend source and fails if a route, action type, reviewer flag or approval check has no label, or if any view formats an identifier itself) and by an e2e scan of every page, tab, expander and dialog for snake_case, UPPER_SNAKE and chunk ids.

**Found and fixed in this pass**
- Inactive tabs were nearly invisible in light mode, and the tab rules never applied: Streamlit 1.68 tabs are react-aria `div[role=tab]` elements, not baseweb buttons. (The earlier e2e tab clicks matched nothing for the same reason.)
- A weekly run is shown as "Awaiting approval" forever by the backend, even after all four actions executed; the page now derives "Completed" from the action states (display only; backend untouched, listed below as an existing quirk).
- In-page links ("Open approvals") were grey on light; the privacy placeholders appeared in questions and in the trace dialog; on phones the sidebar button overlapped the title; the sign-in form sat outside its card; widget CSS repeated one long selector 88 times (now one nested scope).

**Existing behaviour I did not change** (not caused by the redesign): the run status never leaves `awaiting_approval`; the Playwright `/queue` direct URL quirk of Streamlit's default page; flagged drafts the model could not ground still offer "Approve draft" (the reviewer flag is shown above them).

**Limits.** Status-tab counts cannot be styled separately from their labels (Streamlit renders tab text as one string). The theme switch still needs Streamlit's documented `unsafe_allow_javascript` (a native toggle would need a rerun and could not persist across a reload). CSS uses native nesting (Chrome 120+, Safari 17.2+, Firefox 117+).

## 6. Run it

```
cd backend && uv pip install streamlit      # once; Streamlit is not in the backend lock
APP_ENV=dev STREAMLIT_LOCAL_DEV_USER=you@example.com GMAIL_SEND_ENABLED=false uv run --project backend streamlit run streamlit_app/app.py
```

`GMAIL_SEND_ENABLED=` (empty) in a local `.env` makes the backend settings fail to parse; set it to `false` or remove the line.

## 6. Third pass: new visual identity (light by default)

Why: the navy and cyan look read as a generic dashboard, was blue-heavy and cramped. This pass replaced the palette, the shell and every page's layout; the backend, API calls, widget keys and approval flow are untouched (`git diff backend/` is empty).

- **Palette** (`assets/gw.css`): warm paper canvas `#f7f7f4`, white cards, ink text, one deep pine accent `#0f6b5c` for the primary action, active item, progress and focus. Success is a different green, pending is amber, errors are brick red, info is slate. **Light is the default** (`:root`); `html[data-gw="dark"]` is a separate palette (near-black green-grey surfaces, softer teal accent `#36a698`), not an inversion. Token parity, WCAG AA contrast of every text pair and the "no angle bracket in the CSS" rule are tests.
- **Theme switch** (`assets/gw.js`): saved in `localStorage` (`growwai-theme`), applied on `<html data-gw>`, no rerun; a MutationObserver re-syncs the switch after Streamlit re-renders the sidebar; the `storage` event syncs other tabs. Known limit: a user who saved Dark sees a brief light first paint (Streamlit has no pre-paint hook).
- **Shell (top navigation, 2026-12-20)**: a sticky top bar replaced the sidebar. Left: the pulse-line brand mark and the five pages (Weekly Pulse, Approvals, Support Queue, Explainers, Sources) as text links with an accent underline on the current page and count badges on Approvals and the queue. Right: the PII-firewall shield (text below 1400 px), an icon-only Light/Dark switch, and an account menu (a popover with the user, model usage, Demo data for approvers, Sign out). There is no sidebar, so no open/close control. It was removed because Streamlit's collapse and expand buttons were invisible in dark mode (the icon kept its light-theme ink), floated beside the title when closed, and looked out of place. On phones the brand row carries the controls and the page links wrap beneath it; the bar is not sticky there. Streamlit only sets `aria-current` on sidebar navigation, so the current page is marked from Python (`theme.nav_active`, from `st.navigation(...).url_path`), the same way the count badges are (`theme.nav_badges`, both scoped to `.st-key-topnav`). The sign-in card keeps its old position (`.st-key-gate` margin compensates for the page's zero top padding). The former sidebar rules in `gw.css` are now dead code and can be deleted once no other branch touches them.
- **Weekly Pulse**: controls in one card (Reporting period | ISO year, ISO week, Upload CSV, Run weekly loop), a run bar (status, week, dates), a five-phase progress tracker while a run works, one four-cell metric card, then themes and explainer on the left, approvals (accent top edge when something awaits), repeated questions on the right, and the pulse as a document.
- **Approvals / Queue / Explainers / Sources**: item cards with a head (identity, status), body, and one decision bar at the foot; quiet disclosure rows; a bordered table; a pending-actions banner; icon tiles for empty states.
- **Fixed on the way**: the "Reviews analysed" figure and the "too short to theme" hint read keys the backend never writes (`reviews_analysed`, `short_reviews_excluded`); they now read `clustered`, `reviews` and `short_excluded`. Icon glyphs inside popovers rendered as the word "upload"; Streamlit's own `dl` padding indented key-value lists.
- **Checked**: `pytest ../streamlit_app/tests` 54 passed; `node e2e/streamlit-ui.mjs` 31 passed on an empty database and 32 against a seeded one; a scripted browser run of submit, approve draft, approve action, reject action and retire explainer; both themes on all pages at 1440, 1024, 820 and 390 px.
