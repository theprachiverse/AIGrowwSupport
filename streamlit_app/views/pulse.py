"""Weekly Product Pulse: reviews -> themes -> pulse + canonical explainer -> approval gate."""

import re
import time
from datetime import date, timedelta
from urllib.parse import urlparse

import streamlit as st
from streamlit_app import core, labels, theme
from streamlit_app.core import ApiError

TERMINAL = {"awaiting_approval", "completed", "needs_attention", "failed"}

def week_code(y: int, w: int) -> str:
    return f"{y}-W{w:02d}"


def run_label(r: dict) -> str:
    return f"Week {r['iso_week']}, {r['iso_year']}" + (f" · revision {r['revision']}" if r.get("revision", 1) > 1 else "")


def previous_week(today: date | None = None) -> tuple[int, int]:
    iso = ((today or date.today()) - timedelta(days=7)).isocalendar()
    return iso[0], iso[1]


def approval_summary(actions: list[dict]) -> tuple[str, str]:
    """(label, tone), the same wording the Next.js screen used."""
    total = len(actions)
    n = lambda *s: sum(1 for a in actions if a["status"] in s)  # noqa: E731
    awaiting, executed, rejected = n("awaiting_approval"), n("executed"), n("rejected")
    other = total - awaiting - executed - rejected
    if total == 0:
        return "No actions yet", "neutral"
    if awaiting:
        return f"{awaiting} of {total} awaiting approval", "warn"
    if other:
        return f"{other} of {total} need follow-up", "warn"
    if rejected:
        return ("All actions rejected", "err") if rejected == total else (f"{executed} executed · {rejected} rejected", "neutral")
    return f"All {total} actions executed", "ok"


def display_status(run: dict, actions: list[dict]) -> str:
    """The backend leaves a run at `awaiting_approval` for good, even after every action was decided. For the screen, a run
    whose actions are all settled (executed or rejected) reads as completed. Nothing is written back."""
    if run["status"] == "awaiting_approval" and actions and all(a["status"] in ("executed", "rejected") for a in actions):
        return "completed"
    return run["status"]


def explainer_resolution(run: dict) -> tuple[str, str]:
    ex, actions = run.get("explainer"), run.get("actions") or []
    if not ex:
        return "No explainer drafted", "neutral"
    publish = next((a for a in actions if a["type"] == "PUBLISH_CANONICAL_EXPLAINER"), None)
    if ex["status"] == "published" or (publish and publish["status"] == "executed"):
        return "Explainer published", "ok"
    if publish and publish["status"] == "rejected":
        return "Explainer rejected", "err"
    if (publish and publish["status"] == "awaiting_approval") or ex["status"] == "pending_approval":
        return "Explainer awaiting approval", "warn"
    return "Explainer drafted", "neutral"


def host(url: str) -> str:
    try:
        return (urlparse(url).hostname or url).removeprefix("www.")
    except ValueError:
        return url


def wait_for_first_run() -> None:
    """A fragment: after the very first run is queued there is nothing to show until the worker creates it."""
    if core.get("/weekly-runs"):
        st.rerun()


@st.dialog("Reviews behind this theme", width="large")
def trace_theme(t: dict, highlight: int | None = None) -> None:
    st.html(
        f'<div class="gw-ph"><div><h3>{theme.esc(t["label"])}</h3><p>{t["review_count"]} reviews · closest to the theme first</p></div></div>'
    )
    try:
        rv = core.get(f"/themes/{t['id']}/reviews", limit=40 if highlight else 20, offset=0)
    except ApiError as e:
        theme.notice("err", theme.esc(str(e)))
        return
    st.caption(f"Showing {len(rv['reviews'])} of {rv['total']}")
    st.html(
        "".join(
            theme.quote(labels.text(r["text"]), f"RV-{r['id']} · {r['date']} · {'★' * int(r['rating'] or 0)}") for r in rv["reviews"]
        )
        or '<div class="gw-muted">No reviews stored for this theme.</div>'
    )


def render_themes(detail: dict, analysed: int) -> None:
    themes = sorted(detail["themes"], key=lambda x: x["rank"])
    with st.container(key="panel_themes"):
        theme.panel_head(
            "Review themes",
            f"{analysed:,} Play Store reviews analysed · trace a theme to read the reviews behind it" if analysed else "",
        )
        if not themes:
            st.caption("No themes were identified for this run.")
        top = max((t["review_count"] for t in themes), default=1)
        for t in themes:
            with st.container(key=f"trow_{t['id']}"):  # the hairline belongs to the whole row, button included
                c1, c2 = st.columns([10, 2.6], vertical_alignment="center")
                share = round(100 * t["review_count"] / analysed) if analysed else None
                c1.html(theme.rank_row(t["rank"], t["label"], t["review_count"], top, t["is_top3"], share, t.get("description") or ""))
                if c2.button("Trace", key=f"trace_{t['id']}", type="tertiary", icon=":material/manage_search:", help="Read the reviews behind this theme"):
                    trace_theme(t)


def render_pulse(detail: dict) -> None:
    pulse, conf = detail.get("pulse"), detail.get("confusion")
    themes = sorted((t for t in detail["themes"] if t["is_top3"]), key=lambda x: x["rank"])
    with st.container(key="doc_pulse"):
        right = ""
        if pulse:
            right = theme.status_chip(pulse["status"], "Validated" if pulse["status"] == "validated" else None)
        theme.panel_head(f"Generated pulse · revision {detail['revision']}", "", right)
        if not pulse:
            theme.empty("hourglass_empty", "Not generated yet", "The pulse appears here when the run reaches that step.")
            return
        raw = st.toggle("Raw text", key="raw_pulse")
        if raw:
            st.code(pulse["body"], language=None, wrap_lines=True)
            return
        blocks = [b.strip() for b in re.split(r"\n\n+", pulse["body"]) if b.strip()]
        lead = blocks[1] if len(blocks) > 1 else (blocks[0] if blocks else "")
        st.html(
            f'<div class="gw-doc"><h2>Week {detail["iso_week"]} Product Pulse</h2>'
            f'<div class="by">{theme.esc(theme.week_period(detail["iso_year"], detail["iso_week"]))} · {pulse["word_count"]} / 250 words</div>'
            f'<p class="lead">{theme.esc(lead)}</p></div>'
        )
        if themes:
            theme.section("Top themes")
            st.html(
                "".join(
                    f'<div class="gw-li"><span class="n">{t["rank"]:02d}</span><div><b>{theme.esc(t["label"])}</b>'
                    + (f'<span class="x">{theme.esc(t["description"])}</span>' if t.get("description") else "")
                    + f'</div><span class="c">{t["review_count"]}</span></div>'
                    for t in themes
                )
            )
        if conf:
            theme.section("Recurring confusion")
            st.html(f'<p style="font-size:15px;line-height:24px;margin:0 0 8px">{theme.esc(conf["statement"])}</p>')
            ids = (conf.get("evidence_review_ids") or [])[:12]
            if ids:
                st.html('<span class="gw-meta">Evidence&nbsp;</span>' + "".join(theme.chip(f"#RV-{i}", "neutral", mono=True) for i in ids))
        if pulse["quotes"]:
            theme.section("What users said")
            st.html(
                "".join(
                    theme.quote(f"“{labels.text(q['text'])}”", f"RV-{q['review_id']} · {'★' * int(q['rating'] or 0)}")
                    for q in pulse["quotes"]
                )
            )
        if pulse["actions"]:
            theme.section("Recommended actions")
            st.html(
                "".join(
                    f'<div class="gw-li"><span class="n">{n:02d}</span><div>{theme.esc(a)}</div><span></span></div>'
                    for n, a in enumerate(pulse["actions"], 1)
                )
            )


def render_side(detail: dict, repeated: list[dict]) -> None:
    actions = detail.get("actions") or []
    label, tone = approval_summary(actions)
    awaiting = sum(1 for a in actions if a["status"] == "awaiting_approval")
    expl = detail.get("explainer")
    resolution, rtone = explainer_resolution(detail)

    with st.container(key="panel_repeated"):
        theme.panel_head("Repeated support questions", "Asked 5 or more times this week in the support queue")
        if not repeated:
            st.caption(f"No single factual question reached 5 occurrences in week {detail['iso_week']}.")
        top = max((r["count"] for r in repeated), default=1)
        st.html(
            '<div class="gw-rank">'
            + "".join(
                f'<div class="gw-row top{" first" if i == 0 else ""}"><span class="n">{i + 1:02d}</span><span class="t">{theme.esc(r["canonical_text"])}</span>'
                f'<span class="m">{r["count"]}×</span><div class="b"><i style="width:{max(4, round(100 * r["count"] / top))}%"></i></div></div>'
                for i, r in enumerate(sorted(repeated, key=lambda r: -r["count"]))
            )
            + "</div>"
        )
        if expl:
            st.html(
                f'<div class="gw-meta" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:4px">{theme.icon("auto_stories", size=16)}'
                f'<span class="gw-mono">{theme.esc(expl.get("code") or "CE-" + str(expl["id"]))}</span>{theme.chip(resolution, rtone)}</div>'
            )

    with st.container(key="panel_approval"):
        theme.panel_head("Approval", "Nothing leaves GrowwAI without a person approving that exact action", theme.chip(label, tone, dot=True))
        if not actions:
            st.caption("Actions are created once the pulse and explainer pass validation.")
        else:
            st.html(
                '<div class="gw-rank">'
                + "".join(
                    f'<div class="gw-row{" first" if i == 0 else ""}" style="grid-template-columns:minmax(0,1fr) auto"><span class="t" style="font-weight:450">{theme.esc(labels.action(a["type"]))}</span>'
                    f'<span>{theme.status_chip(a["status"], "Approved & executed" if a["status"] == "executed" else None)}</span></div>'
                    for i, a in enumerate(actions)
                )
                + "</div>"
            )
        st.page_link(
            "views/approvals.py",
            label="Review & decide" if awaiting else "Open approvals",
            icon=":material/arrow_forward:",
            width="stretch",
        )

    with st.container(key="panel_explainer"):
        theme.panel_head("Canonical explainer", expl["title"] if expl else "", theme.chip(expl.get("code") or f"CE-{expl['id']}", "neutral", mono=True) if expl else "")
        if not expl:
            st.caption("No explainer was drafted for this run.")
        else:
            st.html(
                '<ul style="margin:0;padding-left:1.1rem">'
                + "".join(
                    f'<li style="margin-bottom:6px">{theme.esc(b["text"])}'
                    + (f'<div class="gw-meta">Source: {theme.esc(b["source_label"])}</div>' if b.get("source_label") else "")
                    + "</li>"
                    for b in expl["bullets"]
                )
                + "</ul>"
            )
            if expl["links"]:
                st.html(
                    '<div style="display:flex;flex-direction:column;gap:4px;margin-top:6px;border-top:1px solid var(--gw-border);padding-top:8px">'
                    + "".join(
                        f'<a href="{theme.esc(u)}" target="_blank" rel="noopener noreferrer" class="gw-mono" style="font-size:12px">{theme.icon("open_in_new", size=14)} {theme.esc(host(u))}</a>'
                        for u in expl["links"]
                    )
                    + "</div>"
                )


def render_detail(run_id: int, polling: bool) -> None:
    """Runs as a fragment. While the run is working it refreshes itself every 4 s without greying out the page."""
    detail = core.get(f"/weekly-runs/{run_id}")
    if polling and detail["status"] in TERMINAL:
        st.session_state.pop("poll_week", None)
        st.rerun()  # finished: leave polling mode and refresh the sidebar counts
    actions = detail.get("actions") or []
    label, tone = approval_summary(actions)
    st.html(
        f'<div style="display:flex;align-items:center;gap:6px 10px;flex-wrap:wrap">{theme.status_chip(display_status(detail, actions))}'
        f'<span class="gw-muted" style="font-size:13px">Week {detail["iso_week"]}, {detail["iso_year"]} · {theme.esc(theme.week_period(detail["iso_year"], detail["iso_week"]))}'
        f'{" · revision " + str(detail["revision"]) if detail["revision"] > 1 else ""}</span>'
        f'<span class="gw-faint" style="font-size:13px">{theme.esc(label)}</span></div>'
    )
    if detail["attention_reason"]:
        theme.notice("err", f"<b>Needs attention:</b> {theme.esc(detail['attention_reason'])}")
    if detail["status"] not in TERMINAL:
        theme.notice("info", f"<b>Running</b>: last step done: {theme.esc(labels.step(detail.get('step')).lower())}. This section refreshes by itself.")

    themes = detail["themes"]
    repeated = detail.get("repeated_questions") or []
    awaiting = sum(1 for a in actions if a["status"] == "awaiting_approval")
    analysed = int(detail["stats"].get("reviews_analysed") or 0) or sum(t["review_count"] for t in themes)
    excluded = int(detail["stats"].get("short_reviews_excluded") or 0)
    top3 = sum(t["review_count"] for t in themes if t["is_top3"])

    theme.stats(
        [
            {"label": "Reviews analysed", "value": f"{analysed:,}", "hint": f"{excluded:,} short reviews excluded" if excluded else "Play Store, this week"},
            {"label": "Themes identified", "value": len(themes), "hint": f"Top 3 cover {round(100 * top3 / analysed)}% of reviews" if analysed and top3 else "Ranked by review volume"},
            {"label": "Recurring questions", "value": len(repeated), "hint": "Asked 5+ times in support"},
            {"label": "Pending approvals", "value": awaiting, "tone": "warn" if awaiting else "", "hint": f"of {len(actions)} actions this week" if actions else "No actions yet"},
        ]
    )

    left, right = st.columns([7, 5], gap="medium")
    with left:
        render_themes(detail, analysed)
    with right:
        render_side(detail, repeated)
    render_pulse(detail)


theme.header("Weekly Product Pulse", "Play Store reviews → themes → a one-page pulse and a canonical explainer, behind a human gate")
theme.toast_from_state()

runs = core.get("/weekly-runs")
runs.sort(key=lambda r: (r["iso_year"], r["iso_week"], r.get("revision", 1)), reverse=True)
queued_week = st.session_state.get("poll_week")  # (year, week) just queued: refresh until that run finishes
if queued_week:
    mine = [r for r in runs if (r["iso_year"], r["iso_week"]) == queued_week]
    if time.time() > st.session_state.get("poll_until", 0) or (mine and mine[0]["status"] in TERMINAL):
        st.session_state.pop("poll_week")
        queued_week = None

# ---------------------------------------------------------------- controls
try:
    data_weeks = core.get("/weekly-runs/review-weeks")
except ApiError:
    data_weeks = []
with_data = {(w["iso_year"], w["iso_week"]): w["reviews"] for w in data_weeks}
default_week = previous_week()  # the last full ISO week

with st.container(key="bar_run"):
    c_pick, c_y, c_w, c_up, c_run = st.columns([3.2, 1.1, 1.1, 1.5, 1.7], vertical_alignment="bottom")
    run_names = {i: run_label(r) for i, r in enumerate(runs)}
    pick = (
        c_pick.selectbox("Reporting period", list(run_names), format_func=run_names.get)
        if runs
        else c_pick.selectbox("Reporting period", ["No runs yet"], disabled=True)
    )
    year = c_y.number_input("ISO year", 2020, 2100, default_week[0], key="wk_year")
    week = c_w.number_input("ISO week", 1, 53, default_week[1], key="wk_week")
    with c_up.popover("Upload CSV", icon=":material/upload_file:", width="stretch"):
        st.caption("Optional: use your own Play Store export instead of reading the public page. Columns: date/at, rating/score, text/content. Rows containing PII are dropped.")
        up = st.file_uploader("Play Store CSV", type="csv", label_visibility="collapsed", key="reviews_csv")
        if up is not None and st.button("Import reviews", key="upload", type="primary", width="stretch"):
            try:
                r = core.post("/weekly-runs/upload", files={"file": (up.name, up.getvalue(), "text/csv")})
                newest = core.get("/weekly-runs/review-weeks")
                if newest:  # point the week pickers at data that exists
                    st.session_state["wk_year"], st.session_state["wk_week"] = newest[0]["iso_year"], newest[0]["iso_week"]
                st.session_state["toast"] = (
                    "success",
                    f"Uploaded CSV ({r['rows_total']} rows): {r['rows_kept']} kept, {r['rows_dropped_pii']} dropped for PII, {r['rows_duplicate']} duplicates skipped.",
                )
                st.rerun()
            except ApiError as e:
                st.error(f"Upload failed: {e}")
    if c_run.button("Run weekly loop", type="primary", icon=":material/play_arrow:", width="stretch"):
        try:
            r = core.post("/weekly-runs", {"iso_year": int(year), "iso_week": int(week)})
            st.session_state["poll_until"] = time.time() + 900
            st.session_state["poll_week"] = (r["iso_year"], r["iso_week"])
            st.session_state["toast"] = (
                "success",
                f"Started the weekly loop for {week_code(r['iso_year'], r['iso_week'])}: reading Play Store reviews, "
                "finding themes, drafting the pulse.",
            )
            st.rerun()
        except ApiError as e:
            st.error(f"Failed to queue weekly run: {e}")
    stored = with_data.get((int(year), int(week)), 0)
    st.caption(
        f"{stored:,} reviews already stored for {week_code(int(year), int(week))}."
        if stored
        else f"No reviews stored for {week_code(int(year), int(week))} yet. The loop reads them from the Play Store (about 30 seconds) unless you upload a CSV."
    )

if not runs:
    theme.empty(
        "monitoring",
        "No weekly runs yet",
        "Pick a week and press Run weekly loop: it reads the Play Store reviews and builds the first pulse.",
    )
    if queued_week:
        st.caption("Queued: waiting for the worker to start the run…")
        st.fragment(run_every=4)(wait_for_first_run)()
    st.stop()

polling = runs[pick]["status"] not in TERMINAL or bool(queued_week)
(st.fragment(run_every=4)(render_detail) if polling else st.fragment(render_detail))(runs[pick]["id"], polling)
