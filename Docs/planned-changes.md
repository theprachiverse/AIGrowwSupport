# Planned changes (most are now implemented; see the checklist)

> **Written:** 2026-12-20 · **Status (updated 2026-12-20 evening):** written as a plan; items 1, 2, 2b, 2c, 6, 7 and the top navigation of 8 have since been built and pushed to `main` (commit ids in the checklist). Still open: 5 (tests, partly), and the remaining ideas in 8. The sections below are the original plan text and are kept as written.
> **Live check (2026-12-20, headless browser, approver code):** the deployed app shows the top navigation with no sidebar, the Light/Dark switch (no System option), Weeks at a glance, New revision, Year/Week to run, and a working Week-over-Week comparison of week 51 with week 50.
> **Who reads this:** any session picking up the Streamlit app (`streamlit_app/`) or the approval flow. Tick items off here when done and add the commit id.

## Checklist (all items; tick when done and add the commit id)

| Done | # | Change | Kind | Touches |
|---|---|---|---|---|
| [x] | 1 | Sign-in error box is pale pink in dark mode (make the inner alert layer transparent) | Bug, do first. Done in `3811f52` | `gw.css` |
| [x] | 2 | Double focus ring on the access-code field | Polish. Done in `3811f52` | `gw.css` |
| [x] | 2b | Sidebar open/close button invisible in dark mode (empty box, dim arrow) | Bug. Done in `3811f52`; the sidebar itself is gone since `dcd0170` | `gw.css` |
| [x] | 2c | Canonical Explainers "Inspect Sources" always empty | Bug. Done in `3811f52` | `api/sources.py`, `views/explainers.py` |
| [x] | 3 | Follow the OS light/dark theme, plus a Light / Dark / System switch, no flash | Feature. Done: Light / Dark / System switch, follows the OS live, no flash (media-query copy of the dark tokens); browser test in `e2e/streamlit-ui.mjs` | `gw.js`, `gw.css`, `theme.py` |
| [x] | 4 | Sign-in screen stays as it is, no toggle (decision only, no work) | Decision | none |
| [~] | 5 | Browser and headless tests for items 1 to 4 | Tests. The fix commits added API and browser checks (`3811f52`, `7e33041`); system-theme tests wait for item 3 | `e2e/streamlit-ui.mjs`, `streamlit_app/tests` |
| [x] | 6 | Week-over-Week "What's changing this week?" with week picker and "data not available" states | Feature. Done in `7282889` ('Weeks at a glance' chart followed in `7fc617c`) | new `compare.py`, `api/weekly.py`, `views/pulse.py` |
| [x] | 7 | Send the pulse email with a confirm step; default recipient (removable) plus free-typed ones | Feature. Done in `bbc4d9a` (ask before sending) and `f61c3ae` (recipient chooser, migration `0004`) | `approvals/actions.py`, `api/actions.py`, `executor.py`, `views/approvals.py`, new migration |
| [~] | 8 | Front-end redesign direction. **Top navigation is built, tested and committed** on branch `feat/top-nav` (commit `dcd0170`, merged into `main` by `413098c` and pushed): 61 headless tests and 36 browser checks pass; the sidebar is gone, which also settles item 2b. Today home, pulse as a story, split-view queue are still ideas | Ideas / in progress | `streamlit_app/` |
| [x] | 2d | Native Streamlit dialogs show near-invisible body text in dark mode (seen on the "Page not found" dialog: title is light, text is dark on dark). checked on the live app in dark mode on 2026-12-20: the "Reviews behind this theme" dialog text measures 5.6 to 15.3 contrast (AA is 4.5) | Bug | `gw.css` |
| [x] | 9 | Hosting: connect the hosted app to Neon (needed for Week-over-Week history). Owner added `DATABASE_URL` (Neon) to the app's Secrets on 2026-12-20; the live app shows its weeks and the Week-over-Week comparison afterwards | Ops | app secrets |

(Original note, before the work.) Items 1 to 5 only touch `streamlit_app/` and `.streamlit/` (plus `api/sources.py` for 2c). Items 6 and 7 touch `backend/`, so wait for the other session to commit. Details for each item are below.

## Ground rules for whoever implements this

- **Another session may be editing `backend/` at the same time** (on 2026-12-20: agent prompts, `rag_agent.py`, `reviewer.py`, `response_loop.py`, `weekly_loop.py`, `scope/templates.py` and their tests). Run `git status` first. Do not overwrite or reformat files you did not mean to change. Prefer a git worktree or a branch, and commit each item separately.
- Items 1 to 5 live only in `streamlit_app/` and `.streamlit/`. They do not touch files the other session edits.
- `gw.css` rule: never write an angle bracket in it, not even in a comment (`st.html` drops the whole stylesheet).
- The UI design is `Docs/ui-redesign.md` (section 6 is the current one). Light is the default today; `e2e/streamlit-ui.mjs` and the tests in `streamlit_app/tests/test_app.py` check that, so update them with the change.
- Run tests with `cd backend && GMAIL_SEND_ENABLED=false uv run pytest ../streamlit_app/tests` (plus `backend/tests/...` for backend items). Browser check: `node e2e/streamlit-ui.mjs`.
- To look at the sign-in page without a database: `APP_ENV=dev`, **no** `STREAMLIT_LOCAL_DEV_USER`, `ACCESS_CODE_APPROVER=<any>`, `MCP_MODE=mock`, `GMAIL_SEND_ENABLED=false`, `DATABASE_URL=sqlite:///<scratch>/x.db`. (`APP_ENV=prod` fails with the repo `.env`, which sets `LOCAL_DEV_USER`.)

---

## 1. Sign-in error box is pale pink in dark mode (bug, do first)

**Seen:** on the sign-in screen in dark mode, a wrong access code shows "That code is not valid." as a pale pink box with dark red text on the dark card. The same happens for every `st.error / st.warning / st.info / st.success` in dark mode (for example "No sign-in is configured", "Too many wrong codes").

**Cause (verified in the browser):** Streamlit draws an alert as two layers. The outer `[data-testid="stAlert"]` is styled correctly by `gw.css:450-453`. The inner `[data-testid="stAlertContainer"]` keeps Streamlit's own light-theme pink background and dark red text (`.streamlit/config.toml` is `base = "light"`) and paints over the outer one. `gw.css:449` only sets its radius.

**Change (`streamlit_app/assets/gw.css`, near line 449):** make `[data-testid="stAlertContainer"]` and the `stAlertContent*` layers `background: transparent` and `color: inherit`, so the tinted outer layer and its text colour show.

**Check:** screenshot the wrong-code error in both themes; add a headless/browser assertion that the alert's painted background is not light when `data-gw="dark"`.

## 2. Double focus ring on the access-code field (polish)

**Seen:** when the password field is focused, a thin teal vertical line shows just left of the eye button, because both the outer `stTextInputRootElement` and the inner `div:has(> input)` get a border and focus ring (`gw.css:405-413`).

**Change:** draw the border and ring on one element only (the root), and make the inner one borderless. Check the focus ring still looks right on the other text inputs and on selects and number inputs.

## 2b. Sidebar open/close control is not visible in dark mode, and looks wrong (bug + design, added 2026-12-20)

**Seen (reproduced in the browser, dark theme):**
- With the sidebar **closed**, the "expand" button is an **empty dark box with no icon**. In light mode it shows a `»` chevron.
- With the sidebar **open**, the "collapse" button is hidden until the mouse is over the sidebar (`visibility: hidden` at rest), and when it shows, the `«` is dim and tiny on the dark sidebar.
- The closed-state expand button floats at about x=290, y=16, detached from everything, right next to the page title, instead of sitting where the sidebar was.

**Cause (verified):** `gw.css:119` and `gw.css:139-140` colour the *button*, but the icon glyph is a nested `[data-testid="stIconMaterial"]` span that carries Streamlit's own light-theme colour `rgba(25, 28, 26, 0.6)` (dark ink at 60%). On the dark surface that is invisible. The button colour never reaches it.

**Minimum fix (`gw.css`, near lines 119 and 139):** for `[data-testid="stSidebarCollapseButton"]` and `[data-testid="stExpandSidebarButton"]` set the nested `[data-testid="stIconMaterial"]` to `color: inherit !important`; give the collapse button a visible resting state (not hidden until hover) and a larger hit area (at least 32px); check hover, focus ring and both themes. Add a browser check that the icon's computed colour has enough contrast against its background in both themes.

**Better fix:** the owner does not like how this control looks, so see item 8 (a top navigation bar removes the sidebar toggle altogether).

## 2c. Canonical Explainers: "Inspect Sources" is always empty (bug, found 2026-12-20)

**Seen:** on the Canonical Explainers page, opening "Inspect Sources" on any explainer shows nothing at all (an empty expander).

**Cause (read from the code, not yet reproduced against data):**
- The view (`views/explainers.py:58-65`) calls `GET /claims?explainer_id=<id>` and prints whatever comes back. `api/sources.py:40-57` answers from the `claims` table.
- **Nothing ever writes explainer claims.** The only place that creates `Claim` rows is the response loop, for drafts (`pipelines/response_loop.py:174`, `Claim(draft_id=...)`). The weekly loop builds the explainer with bullets that already carry `text`, `chunk_id` and `source_id` (`pipelines/weekly_loop.py:514-523`) but never saves them as claims, and `publish_explainer` (`approvals/executor.py:31-51`) copies the bullets into `canonical_chunks` only. So the list is always `[]` and the page prints nothing, with no message.
- Drafts are fine: their claims exist, so "Inspect sources" works in the Support Queue.

**Fix (recommended, no pipeline change):**
1. `api/sources.py` `claims()`: when `explainer_id` is given, build the rows from that explainer's saved `bullets` (bullet text, then `chunk_id` to `Chunk` to `Source` for the URL, title and as-of date; fall back to `source_id` when a bullet has no `chunk_id`). Same response shape as today, so the view keeps working. This also fixes explainers that already exist in any database (the owner's included), which writing claims at creation time would not.
2. `views/explainers.py`: if the result is empty, show "No source details were recorded for this explainer." instead of a blank expander.
3. Optional later: also write `Claim(explainer_id=...)` rows in the weekly loop's explainer step. That touches `weekly_loop.py`, which another session was editing on 2026-12-20, so leave it until that is committed; it is not needed once step 1 is done.

**Check:** a backend API test (an explainer with bullets returns one row per bullet with URL, title, date; an explainer with no bullets returns an empty list); a headless page test that the expander shows sources, and the message when there are none.

## 3. Follow the system theme, keep a manual switch

**Today:** nothing reads the OS setting. `assets/gw.js` defaults to `"light"` on lines 8, 11 and 17; `theme.theme_switch()` starts with Light pressed; `config.toml` is pinned to light; `gw.css` `:root` holds the light tokens and `html[data-gw="dark"]` the dark ones.

**Wanted:** first visit follows `prefers-color-scheme`; a manual choice overrides it and is remembered (`localStorage`, key `growwai-theme`); the page follows live OS changes while no manual choice exists.

**Changes:**
1. `gw.js`: resolve the mode as saved choice, else `matchMedia("(prefers-color-scheme: dark)")`; add a `change` listener that applies only while nothing is saved. Store `"system"` explicitly (or remove the key) when the user picks System.
2. `theme.theme_switch()` and the `.gw-seg` CSS: make it three-way, **Light / Dark / System**. With only two buttons a user who picked Dark can never go back to following the system. Keep `aria-pressed` and labels right; `sync()` in `gw.js` must handle the third button.
3. No flash of the wrong theme: the script runs after the page mounts, so a dark-OS user would see light first. Repeat the dark tokens under `@media (prefers-color-scheme: dark) { :root:not([data-gw="light"]) {...} }` in `gw.css`. Keep the two dark blocks identical (the token-parity test in `streamlit_app/tests` should be extended to cover this; ideally generate one from the other).
4. Native pieces that do not follow the switch (code blocks, toasts, popovers, dropdown menus, scrollbars, `color-scheme`): check each in dark mode; `config.toml` stays light, so CSS has to cover them.
5. `.streamlit/config.toml`: keep `base = "light"` (it only matters for first paint and native pieces), or document why it changes.

**Check:** browser test with `colorScheme: 'dark'` and `'light'` and no saved choice (expect the matching theme, no flash), then a saved choice (expect it wins), then System (expect it follows again). Update `e2e/streamlit-ui.mjs` (it currently expects light by default) and the tests that assert the default. Update `Docs/ui-redesign.md`.

## 4. Sign-in screen: keep it as it is (decided 2026-12-20)

**Owner decision:** the sign-in card keeps its current layout. No theme toggle is added to it. `theme.inject()` already runs on the gate (`core.py:202`), so once item 3 is done the sign-in screen follows the OS theme (and any choice saved earlier in this browser) automatically. Only the two visual bug fixes (items 1 and 2) apply to it. The toggle stays in the sidebar only.

## 5. Tests for the above

- Browser: wrong-code error readable in both themes (item 1); focus ring (item 2); system / manual / system-again (item 3); the sign-in screen follows the OS theme with no toggle on it and is otherwise unchanged (item 4).
- `streamlit_app/tests/test_app.py` covers the gate logic but not how it looks; add the visual checks to `e2e/streamlit-ui.mjs` instead.

---

## 6. Week-over-Week Intelligence on the Weekly Pulse page

**Goal:** a compact "What's changing this week?" section: new, growing, declining, stable themes; review counts and percentage share for both weeks; the most significant change highlighted; expandable detail per theme; a clear "no previous week" state.

**Rules the owner set:** reuse stored weekly analysis; do not rerun the AI pipeline; deterministic Python only; compare share as well as counts; never invent a comparison or trend; no new agent, API or dependency; do not change theme identification, approval or support flows; keep the redesigned look.

**Cost and quality:** zero extra LLM tokens (two DB reads plus numpy). Quality risk is accuracy, not the pipeline, so see the matching notes below.

**Data to reuse:** `WeeklyRun` (`iso_year`, `iso_week`, `revision`, `status`, `stats`), `Theme` (`label`, `description`, `review_count`, `rank`, `is_top3`, `centroid`), all in `backend/app/db/models.py`. The Streamlit side reads `stats` and `themes` in `views/pulse.py` (around lines 92-96 and 298).

**Design notes (found by reading the code, 2026-12-20):**
- **There is no stable theme identity across weeks.** `Theme.label` is the LLM display name, reworded each week. The stable `category` (`out.label` in `weekly_loop.step_label`, line 316) is only held in memory and never saved. Do not match on label text alone.
- **Match with the saved `Theme.centroid`** using cosine similarity (numpy is already used): exact label match first, then mutual best centroid match above a threshold. This needs no pipeline change. Calibrate the threshold on two or three real weeks before trusting it. A theme with no confident match should read "no confident match", not "new".
- **Share denominator:** use the sum of the week's theme `review_count`s, not total reviews. Short praise reviews are counted in the praise theme and short low-rated ones are left unthemed, so total reviews would shift every share.
- **Noise guard:** with a few dozen reviews a week, 4 to 6 is not a trend. Call a theme growing or declining only if both the share moves by at least about 3 points and the count by at least about 3; otherwise stable. Show a low-volume hint when either week is small. Thresholds are constants in one place.
- **Choosing the previous week:** take the latest finished revision of each week (`weekly_runs` is unique on year, week, revision); handle ISO year rollover (week 1 versus 52 or 53); if a week was skipped, compare with the last available week and say so ("vs week 48, two weeks ago"); if there is none, show "No previous week analysed, so no comparison yet".
- Also show themes that disappeared (present last week, absent now) as one quiet line.
- `merge_same_category` edits `review_count` and deletes folded themes, so compare the saved (post-merge) numbers.
- Do not let an LLM write the comparison text; use templates ("Hidden Charges grew from 12% to 21% (+9 pts)").

**Where to put it:** one new pure module, for example `backend/app/pipelines/weekly/compare.py`, taking two lists of `(label, count, centroid)` and returning the comparison; no DB access inside, so it is unit-testable with fixtures. The Streamlit section is a new block in `views/pulse.py` using existing `theme.py` helpers; add only a few `gw-` CSS classes. Cache the comparison per run id (`st.cache_data`).

**Visualization:** one row per theme with a diverging bar (growing in accent, declining muted, stable grey), a banner for the biggest shift, and an `st.expander` per theme for counts, share, last week's label and match confidence. Plain HTML and CSS in the current palette; no plotly or altair.

```
What's changing this week?          Week 51 vs Week 50 · 412 vs 389 reviews
  Biggest shift: Hidden charges  12% -> 21%  (+9 pts, +31 reviews)
  NEW        Login failures             8%   (new)
  GROWING    Hidden charges            21%   +9 pts
  DECLINING  App crashes                9%   -6 pts
  STABLE     Withdrawals               14%   +/-1 pt
```

### Week choice and "data not available" (owner decisions 2026-12-20)

**Owner decisions:** (a) by default compare with the **last available week** and always say which two weeks are being compared; (b) let the user **pick the weeks to compare** inside the section; (c) if the picked week has no data, say so plainly and tell them what to do next.

**What the code gives us (researched 2026-12-20):**
- `GET /weekly-runs` lists the latest 50 runs (all revisions). `GET /weekly-runs/review-weeks` lists ISO weeks that have stored reviews and how many (`api/weekly.py:103-115`). Together they tell us, per week, whether it was analysed, only has reviews, or has nothing.
- `GET /weekly-runs/{id}` returns the themes (label, description, count, rank) but **not the centroids** (`api/weekly.py:139`). Matching themes by centroid therefore needs **one new read-only endpoint**, for example `GET /weekly-runs/{id}/compare?with=<run id or auto>`, that does the whole comparison in Python on the server side and returns a small result. The Streamlit app calls the API in-process (`core.get`), so this is a normal addition to `api/weekly.py` plus the pure module above. No pipeline file changes.
- Weeks can be missing for ordinary reasons: the loop runs on a cron (`settings.weekly_cron`), and the hosted Streamlit app sleeps after about 12 hours of no visits, so a scheduled week can be skipped.
- Any ISO week can be run by hand: the page already has ISO year and week inputs and a **Run weekly loop** button (`views/pulse.py:346-376`), which posts to `POST /weekly-runs`. Forcing a new revision of an existing week is approver-only (`force`).
- A run reads the Play Store only if `PLAY_STORE_FETCH=true` (default `false`, `settings.py:87`). The reader goes newest first back to the start of the requested week (`scripts/collect_reviews.py:110-118`, 1.5 s per page of 200), so older weeks take longer. Cap: 150,000 reviews fetched.

**Which weeks count as "available":** only runs whose status is `awaiting_approval` or `completed` (themes are saved, labelled and ranked). A `failed` or `needs_attention` run, or one still running, is not compared. If a week has several revisions, use the latest finished one. If a run has themes but no saved centroids (older rows), match by exact label only and say matching was limited; if that finds nothing, treat the week as unavailable. Never fill a gap with guesses.

**UI inside "What's changing this week?":**
- Two selectors: **This week** (defaults to the run being viewed) and **Compare with**.
  - **Compare with** defaults to *Auto: last available week*.
  - Its options are the recent ISO weeks before the viewed week: **at most 12, or fewer if fewer exist** (owner decision 2026-12-20). List the weeks from the viewed week back to the earliest week that has any data, capped at 12. Weeks inside that range with no data are still listed (tagged **no data**) so a gap can be picked and explained; weeks before the earliest data are not listed. Each is tagged **analysed**, **reviews stored, not analysed** or **no data**, so people see why something cannot be chosen.
- A one-line banner always names the pair, for example "Comparing week 51 (14-20 Dec) with week 49 (30 Nov-6 Dec). Week 50 has no analysis, so it was skipped."
- If the picked week is unavailable, replace the chart with a clear notice (the state, one sentence why, the next steps below). Never show numbers for it.

**Next steps shown for each unavailable state:**

| State of the picked week | What to tell the user | Action offered |
|---|---|---|
| Reviews stored, no run | "Week N has N reviews stored but was not analysed." | **Prepare week N**: sets the existing ISO year and week inputs to that week (it does **not** run anything); the user then presses the existing **Run weekly loop** (reuses the stored reviews, no Play Store read) |
| No reviews, no run | "No reviews or analysis for week N." | Same **Prepare week N**, with the note that running it reads the Play Store (about 30 s or more for older weeks) and only works if `PLAY_STORE_FETCH` is on; otherwise "Import a Play Store CSV for that week" (the existing Upload CSV control) |
| Run exists but `failed` / `needs_attention` | Show its `attention_reason` | "Open that run" (select it in Reporting period); approvers can re-run with a new revision |
| Run still working | "Week N is still being analysed." | Nothing; the section refreshes when it finishes |
| Run exists without usable theme data | "Week N cannot be compared (no saved theme data)." | Approver: re-run as a new revision |
| Week before any data exists / future week | "Nothing to compare yet." | None |

**Why there is no Run button here (found in the code):** running a past week is a full weekly run, not a light backfill. It makes LLM calls (free-tier quota, see `Docs/deploy.md`), writes a pulse and an explainer, and **creates four pending approval actions for that old week** (doc, explainer, Gmail draft, publish) that land in the approvals queue. **Decided (owner, 2026-12-20, on the recommendation):** the comparison section has **no Run button**. It only offers **Prepare week N** (pre-fills the existing year and week inputs, no run, zero tokens) and a short note: "Running it uses model quota and adds approval items for that week." Reason: a one-click run beside a chart invites accidental runs that burn the free quota, and it fills the approvals queue with old items that could be approved by mistake and publish stale content. The existing **Run weekly loop** stays the only way to start a run. A themes-only backfill that avoids those side effects would mean changing the weekly pipeline, which the owner ruled out for this feature, so do not build it here; note it as a possible later option.

**Tests:** fixtures for new / growing / declining / stable / disappeared, a skipped week (auto picks the last available and says which), no previous week, every unavailable state in the table above (right message and right next step, no numbers shown), a manual pick of an unavailable week, a tiny-volume week, ISO year rollover, and share versus count disagreeing (volume doubled). Run it on two real weeks once they exist in the database (not checked on 2026-12-20).

---

## 7. Send the pulse email and change the recipient

### What already exists (read on 2026-12-20; do not rebuild it)

- **Draft:** `GMAIL_DRAFT_PULSE` action, created per weekly run by `approvals/actions.create_actions_for_run`. Approving it creates a Gmail draft through the MCP server.
- **Send:** `actions.send_reviewed_draft` creates a `GMAIL_SEND_PULSE` action, already approved and bound to the exact hash of the draft the approver reviewed. API: `POST /actions/{id}/send` (`api/actions.py:165`, approver role). The executor sends with `gmail.send_email` (`approvals/executor.py:158-181`).
- **Switch:** off by default. `GMAIL_SEND_ENABLED=false` in `.env.example`, `Docs/deploy.md` and the Streamlit secrets example. While off, the button is not shown (`views/approvals.py:92-138`). Turning it on needs the secret set **and** the live MCP server (`MCP_MODE=live`, `MCP_URL`, `MCP_AUTH_TOKEN`; the MCP server is deployed, see `Docs/status.md`).
- **Recipients:** only from the `GMAIL_PULSE_TO` setting (a JSON list). The action's `target["to"]` is the reference string `env:GMAIL_PULSE_TO`, resolved when the action runs (`executor.py:159`). The executor already accepts an explicit list in `target["to"]`, but nothing creates one.

### Why changing the recipient is not a one-liner

1. **The PII firewall.** `PendingAction.target` is a `CleanJSONType` column, which re-scans everything written for PII. An email address is PII, so storing addresses in `target` would be redacted or rejected. That is why the design says "no addresses in the database" (`actions.py:35`).
2. **Hash binding.** `target` is part of `action_hash`. Changing the recipients changes the hash, so the approver must see and approve the new one. This is a feature (PS 6: nothing is sent unless that exact action was approved).
3. **The draft already exists in Gmail** once it is executed. Recipients on an executed draft cannot change; the existing path for that is `reissue_draft_email` (makes a new draft action; the old Gmail draft stays for a person to delete).

### Decision (owner, 2026-12-20): one default recipient plus free-typed addresses (option B)

- **Default recipient:** the owner's own address, kept **only** in the `GMAIL_PULSE_TO` setting (secret), exactly as today. It is pre-filled in the "To" list and stays a reference (`env:GMAIL_PULSE_TO`), so it is not stored in the database. **Do not write the address into any repo file or doc: the repo is meant to be public** (Streamlit Community Cloud needs a public repo).
- **Extra recipients:** typed freely by an approver, stored with option B below (new plain column, strict validation, masked in the audit log, included in the action hash).
- The "To" list shown to the approver and in the send confirmation is the default plus the extras, in full.
- **Decided (owner, 2026-12-20):** the default recipient **can be removed** for an email (for example to send only to a different person). Give it a remove control like any other recipient; the list must still have at least one recipient before approval or send.
- Option A (named lists) is **not** chosen; it is kept below only as the alternative that was considered.

### Options (A was considered, B chosen)

- **A. Named recipient lists (recommended if "change" means choose between known groups).** A setting such as `GMAIL_RECIPIENT_LISTS={"growth":[...],"leadership":[...]}`. The action stores only the list name (`"to": "list:growth"`); the executor resolves it. No addresses in the database, firewall untouched. Limit: a new address needs a settings change.
- **B. Free-typed addresses (what the instructor demo probably wants).** Add a narrow, explicit exception: a new plain JSON column (for example `pending_actions.recipients`, migration `0004`) that is **not** a `CleanJSONType`, filled only by a strict email validator, included in `action_hash`, and shown in full in the preview. Audit rows store masked addresses only (`j***@domain`). This weakens the "no addresses in the database" rule on purpose, so document it in `Docs/architecture.md` and decide it explicitly.
- Either way: guardrails.
  - Approver role only.
  - Change allowed only while the draft is `awaiting_approval`, or by reissuing a new draft.
  - Maximum 5 recipients, de-duplicated, lower-cased.
  - Optional allowed-domain setting (`GMAIL_ALLOWED_DOMAINS`).
  - Every change written to `audit_log`.
  - The eval harness refuses non-allowlisted recipients (`Docs/eval.md`, GATE-11): keep that working.

### Changes for the chosen option

1. **Backend (`backend/app/approvals/actions.py`):** `set_draft_recipients(s, action_id, recipients, user_email)`, modelled on `refresh_draft_email` (same checks: type, status `awaiting_approval`; recompute `payload_hash`; audit). For an executed draft, extend `reissue_draft_email` to take recipients.
2. **API (`backend/app/api/actions.py`):** `POST /actions/{id}/recipients`, approver only, 409 on conflict, returns the new hash. `_recipients()` (line 84) must resolve the new target shape. Validate with a strict email check and the limits above.
3. **Executor (`approvals/executor.py:159`):** resolve the new reference or column; keep failing with "no recipients configured" when empty.
4. **Streamlit (`views/approvals.py`):** an "Edit recipients" control on an awaiting-approval draft (text area with one address per line, or a list picker for option A), live validation, a clear preview of the final "To" list, and the new hash after saving. Change the Send button from the fixed text "Send Pulse Email to Growth Team" (line 131) to show the actual recipients, with the confirm step described under "Owner requirement" before anything is sent.
5. **Switch on in the hosted app:** set `GMAIL_SEND_ENABLED=true` in the app secrets and confirm the live MCP values are present. Add the new settings to `streamlit_app/secrets.example.toml`, `.env.example`, `Docs/deploy.md`.
6. **Docs:** update `Docs/architecture.md` (the action table and recipient rule), `Docs/requirements_coverage.md` (the send row) and `Docs/status.md`.

### Owner requirement (2026-12-20): sending must always be asked first, never automatic

- **Nothing sends by itself.** Approving a draft only creates the Gmail draft; it must never send. No scheduled or automatic send, and no send as a side effect of any other click. Keep `GMAIL_SEND_ENABLED` default off.
- **Today's gap:** the Send button (`views/approvals.py:131-134`) posts to `/actions/{id}/send` on a single click, with no confirmation step. Add one.
- **Confirmation step:** clicking "Send" opens a confirmation (a Streamlit `@st.dialog`) that states: "Send this pulse email now?", the **full recipient list**, the subject, the week, and that it cannot be undone. Two buttons: **Send now** and **Cancel**. Only "Send now" calls the API. Cancel, closing the dialog, or a page rerun sends nothing. Disable the button after the click so a double click cannot queue two sends (the backend already refuses a second live send for the same pulse).
- **The recipients the person confirmed must be the recipients that get the mail.** With option A, or while recipients are still the `env:GMAIL_PULSE_TO` reference, the hash does not cover the resolved addresses, so a settings change between review and send could change who receives it. The send request should therefore also carry the recipient list shown in the dialog (or a hash of it), and `send_reviewed_draft` should refuse with 409 if the resolved list differs.
- **Tests:** clicking Send alone makes no API call; Cancel makes none; Send now makes exactly one; approving a draft never creates a `GMAIL_SEND_PULSE` action; a changed recipient list between confirm and send returns 409; the send switch off hides the button.

### Tests

- `backend/tests/api/test_api.py` (around lines 208-231: draft, send switch off and on): recipients rejected when invalid, too many, outside the allowed domain; changed only before approval; hash changes after the edit; approving the old hash fails with 409; the send action carries the edited recipients; a draft already executed needs reissue.
- Evals state diffs (`approve.GMAIL_DRAFT_PULSE`) and `test_ps_6_sending_needs_a_separate_explicit_approver_click` must still pass.
- Streamlit headless test for the new control, plus a browser check in both themes.
- **Do not send real mail in tests.** Use `MCP_MODE=mock` (rows in `mcp_mock_calls`). A live check is one draft to the owner's own address, never a send, unless the owner says otherwise.

---

## 8. Front-end design direction (ideas, to decide; written 2026-12-20)

**Context:** the owner dislikes the sidebar open/close look and asked for ideas for a better front end. These are options with their cost, not decisions. The app is a working console for a support lead and a growth lead (review drafts, approve actions, read the weekly pulse), so the model to copy is a calm operations tool (Linear, Stripe Dashboard, Vercel), not a marketing page.

**Constraint to remember:** the app runs as Streamlit (the only free host with no card is Streamlit Community Cloud). Everything below must be CSS, our own HTML in `st.html`, and Streamlit layout. A fully custom front end exists in `frontend/` (Next.js), but it needs a backend host that was not found for free (see `Docs/deploy.md`), so it stays a showcase unless that changes.

Ideas, roughly in order of value for effort:

1. **Top navigation instead of the sidebar (fixes item 2b for good).**
   - Use `st.navigation(..., position="top")` (check it is available in the pinned Streamlit 1.68) with our own header: brand on the left, pages in the middle with the count badges, theme switch and user menu on the right.
   - No collapse control, more room for content, and it works on small screens. The nav badges code (`theme.nav_badges`) needs adapting to the top bar.
   - Fallback if it is not wanted: keep the sidebar, apply the 2b fix, and add our own slim collapse button in the sidebar header that clicks the native one, with the state remembered.
2. **A "Today" home view** (new first page): one screen answering "what needs me now?" with pending approvals, drafts flagged for compliance, the current week's run status, and a link into each. A support lead sees the queue first; a growth lead sees the pulse first.
3. **Weekly Pulse as a story, not a list.** A short headline sentence, a share-of-voice bar for the themes, tiny trend sparklines per theme across the last weeks, and the Week-over-Week section (item 6) near the top. Use the dataviz skill's palette rules for the charts so both themes stay readable.
4. **Support Queue as a split view:** list on the left, the selected draft on the right (answer, cited sources, reviewer flags, approve or reject), so a reviewer never loses their place. Optional keyboard shortcuts (j / k to move, a to approve) if they can be done safely in Streamlit.
5. **Approvals that show consequences:** for each action show exactly what will happen and where (the email as the recipient sees it, the doc text to append), one clear primary button, and the send confirmation from item 7. An audit timeline per action (who, when) is cheap because `audit_log` already exists.
6. **Polish layer:** skeleton loaders instead of spinners, empty states that say what to do next, consistent motion (150 ms, respects reduced motion), a compact/comfortable density option, and a visible "Privacy shield" popover that shows how many items were redacted (data already exists as PII counts).

**Recommendation:** do 1 (top navigation) first because it removes the reported problem and frees space, then 2 and 3 for the biggest visible improvement, then 4 and 5. Do not start a big redesign without the owner picking the direction.

## 9. Hosting: why a backend is needed, and what Vercel and Neon can do (answered 2026-12-20)

**What the backend is:** not just an API. One process runs (a) the FastAPI endpoints, (b) a **job worker** that keeps polling the `jobs` table and runs the weekly loop (several minutes: Play Store read, embeddings, clustering, LLM calls) and the response loop, (c) the **scheduler** (cron for the weekly run), (d) the **embedding model** (fastembed) and the 47 MB retrieval index held in memory (about 1 GB measured, 919 MB with `RERANK=false`). See `Docs/deploy.md`.

**Neon:** a Postgres database only (with pgvector). It stores data; it runs no code. Using it **replaces the database, not the backend**.

**Vercel:** good for the Next.js front end and for small Node functions (the MCP server already runs there). The Python backend does not fit its serverless functions: no long-running worker or scheduler, short time limits per request, a size limit on the function bundle, and the embedding model plus index would reload on every cold start. These limits are from general knowledge of the platform and should be re-checked before relying on this answer. Re-architecting the backend into short serverless jobs would be a large change with a retrieval-quality risk.

**So the practical combination is:** Streamlit Community Cloud (UI + backend + worker in one process, free, no card) **plus Neon for persistent data**. Vercel stays for the MCP server (and the Next.js showcase if a backend ever becomes available).

**Why Neon matters for the planned features:** without `DATABASE_URL`, the hosted app uses SQLite in a temp directory that **resets when the host restarts the app**. Week-over-Week (item 6) needs the previous weeks' saved analysis, and the approvals and audit history must survive restarts too. So item 6 only works on the hosted app if it is connected to Neon (or another Postgres).

**Status of Neon (unverified):** the local `.env` points at a Postgres on `localhost`, not Neon, and Streamlit Cloud secrets cannot be read from here. The owner thinks Neon is already connected; confirm by checking that `DATABASE_URL` in the hosted app's secrets is the Neon string (`streamlit_app/secrets.example.toml`).

**Things to check when connecting Neon:** the free tier pauses after 5 idle minutes and has a monthly compute allowance, so make sure the worker's polling does not keep the database awake all month and that the first query after a pause is retried rather than failing; the first migration runs `CREATE EXTENSION vector` (Neon supports it); Neon's SSL string needs `?sslmode=require`.

## Suggested order

1. Item 1 (two lines of CSS, own commit), then items 2 and 2b (small CSS fixes). Item 2c (empty Inspect Sources) is a small backend read change plus a view message: do it with item 7 or right after the other session commits, because it touches `api/sources.py` only and can go earlier if that file is free.
2. Items 3 and 5 together (system theme, tests). Item 4 needs no work (sign-in stays as it is).
3. Item 7 (send and change recipient). Backend work: do it after the other session has committed its `backend/` changes.
4. Item 6 (Week-over-Week, with the week selector and unavailable states). Also backend (new compare endpoint) plus `views/pulse.py`; same caution.
5. Update `Docs/ui-redesign.md`, `Docs/status.md` and tick items here.

## Decided on 2026-12-20

- Recipients: one default (the owner's address, kept only in the `GMAIL_PULSE_TO` secret) plus free-typed addresses (option B).
- Sign-in screen: unchanged, no toggle on it.
- Week-over-Week: compare with the last available week by default and name the two weeks; the user can pick other weeks; an unavailable week shows why and the next steps.
- Sending: always asked first, never automatic.
- The default recipient can be removed for an email (at least one recipient must remain).
- The comparison section has no Run button: it offers "Prepare week N" (pre-fills the existing year and week inputs) and a note about quota and approval items. This was recommended because it uses no tokens until the user deliberately runs, and it avoids filling the approvals queue with stale items.
- "Compare with" lists at most 12 weeks, or whatever exists.

## Open questions for the owner

None at the moment. Ask again if a new decision comes up while building.
