"""Weekly Product Pulse: reviews -> themes -> pulse + canonical explainer -> approval gate."""

import re
import time
from datetime import date, timedelta

import streamlit as st
from streamlit_app import core, theme
from streamlit_app.core import ApiError

TERMINAL = {"awaiting_approval", "completed", "needs_attention", "failed"}


def week_code(y: int, w: int) -> str:
    return f"{y}-W{w:02d}"


def run_label(r: dict) -> str:
    return f"{week_code(r['iso_year'], r['iso_week'])} · {r['status'].replace('_', ' ')}" + (
        f" · rev {r['revision']}" if r.get("revision", 1) > 1 else ""
    )


def previous_week(today: date | None = None) -> tuple[int, int]:
    iso = ((today or date.today()) - timedelta(days=7)).isocalendar()
    return iso[0], iso[1]


def wait_for_first_run() -> None:
    """A fragment: after the very first run is queued there is nothing to show until the worker creates it."""
    if core.get("/weekly-runs"):
        st.rerun()


def render_detail(run_id: int, polling: bool) -> None:
    """Runs as a fragment. While the run is working it refreshes itself every 4 s without greying out the page."""
    detail = core.get(f"/weekly-runs/{run_id}")
    if polling and detail["status"] in TERMINAL:
        st.session_state.pop("poll_week", None)
        st.rerun()  # finished: leave polling mode and refresh the sidebar counts
    if detail["attention_reason"]:
        st.warning(f"**Needs attention:** {detail['attention_reason']}")
    if detail["status"] not in TERMINAL:
        st.info(f"Running: step **{detail.get('step') or 'queued'}**. This section refreshes by itself.")

    themes = detail["themes"]
    pulse, conf, expl = detail.get("pulse"), detail.get("confusion"), detail.get("explainer")
    repeated = detail.get("repeated_questions") or []
    actions = detail.get("actions") or []
    awaiting = sum(1 for a in actions if a["status"] == "awaiting_approval")
    analysed = int(detail["stats"].get("reviews_analysed") or 0) or sum(t["review_count"] for t in themes)

    k = st.columns(4)
    theme.kpi(k[0], "Reviews analysed", analysed, "💬", hint="Play Store, this week")
    theme.kpi(k[1], "Themes identified", len(themes), "🏷️", hint="Ranked by review volume")
    theme.kpi(k[2], "Recurring questions", len(repeated), "🔁", "primary", hint="Asked 5+ times this week")
    theme.kpi(
        k[3],
        "Pending approvals",
        awaiting,
        "⏳",
        "warning" if awaiting else "secondary",
        hint=f"of {len(actions)} actions this week" if actions else "No actions yet",
    )
    st.write("")

    left, right = st.columns([1.55, 1])
    with left:
        with st.container(border=True):
            theme.section("Review themes")
            if not themes:
                st.caption("No themes yet.")
            top = max((t["review_count"] for t in themes), default=1)
            for t in sorted(themes, key=lambda x: x["rank"]):
                theme.bar(
                    f"{t['rank']}. {t['label']}",
                    t["review_count"],
                    top,
                    t["is_top3"],
                    "· top 3" if t["is_top3"] else "",
                )
                if t.get("description"):
                    st.caption(t["description"])
                with st.expander(f"Reviews behind “{t['label']}”"):
                    try:
                        rv = core.get(f"/themes/{t['id']}/reviews", limit=10, offset=0)
                        st.caption(
                            f"Showing {len(rv['reviews'])} of {rv['total']} reviews (closest to the theme first)"
                        )
                        for r in rv["reviews"]:
                            st.markdown(
                                f"<div class='gw-quote'>{theme.esc(r['text'])}<div class='gw-meta'>RV-{r['id']} · {theme.esc(r['date'])} · {'★' * int(r['rating'] or 0)}</div></div>",
                                unsafe_allow_html=True,
                            )
                    except ApiError as e:
                        st.warning(str(e))
        with st.container(border=True):
            theme.section("Generated Weekly Pulse")
            if not pulse:
                st.caption("The pulse is generated after the themes. It appears here when the run reaches that step.")
            else:
                st.markdown(
                    theme.chip(pulse["status"].replace("_", " ").title(), "primary")
                    + theme.chip(f"{pulse['word_count']} words", "neutral"),
                    unsafe_allow_html=True,
                )
                if st.toggle("Raw text", key="raw_pulse"):
                    st.code(pulse["body"], language=None, wrap_lines=True)
                else:
                    for b in (x.strip() for x in re.split(r"\n\n+", pulse["body"])):
                        if b:
                            st.markdown(b)
                if conf:
                    theme.section("Recurring confusion")
                    st.write(conf["statement"])
                    if conf.get("evidence_review_ids"):
                        st.markdown(
                            "".join(theme.chip(f"#RV-{i}", "neutral") for i in conf["evidence_review_ids"][:12]),
                            unsafe_allow_html=True,
                        )
                if pulse["quotes"]:
                    theme.section("What users said")
                    for q in pulse["quotes"]:
                        st.markdown(
                            f"<div class='gw-quote'>“{theme.esc(q['text'])}”<div class='gw-meta'>RV-{q['review_id']} · {'★' * int(q['rating'] or 0)}</div></div>",
                            unsafe_allow_html=True,
                        )
                if pulse["actions"]:
                    theme.section("Recommended actions")
                    for n, a in enumerate(pulse["actions"], 1):
                        st.markdown(f"**{n:02d}** &nbsp; {a}")

    with right:
        with st.container(border=True):
            theme.section("Repeated support questions")
            if not repeated:
                st.caption("No question was asked five times this week.")
            for r in repeated:
                st.markdown(
                    f"**{theme.esc(r['canonical_text'])}**  \n" + theme.chip(f"asked {r['count']}×", "warning"),
                    unsafe_allow_html=True,
                )
        with st.container(border=True):
            theme.section("Approval")
            st.write("Nothing leaves GrowwAI without a person approving that exact action.")
            st.markdown(
                theme.chip(
                    f"{awaiting} awaiting" if awaiting else ("All decided" if actions else "No actions yet"),
                    "warning" if awaiting else "primary",
                ),
                unsafe_allow_html=True,
            )
            st.page_link(
                "views/approvals.py",
                label="Review & decide" if awaiting else "Open approvals",
                icon=":material/task_alt:",
            )
        with st.container(border=True):
            theme.section("Canonical explainer")
            if not expl:
                st.caption("No explainer for this run yet.")
            else:
                st.markdown(
                    f"**{theme.esc(expl['title'])}**  \n"
                    + theme.chip(expl["status"].replace("_", " ").title(), "secondary")
                    + (theme.chip(expl["code"], "neutral") if expl.get("code") else ""),
                    unsafe_allow_html=True,
                )
                for b in expl["bullets"]:
                    st.markdown(f"- {b['text']}")
                for u in expl["links"]:
                    st.markdown(f"[{u}]({u})")


theme.header(
    "Weekly Product Pulse",
    "Play Store reviews → themes → one-page pulse and a canonical explainer, behind a human gate",
)

if "toast" in st.session_state:
    kind, msg = st.session_state.pop("toast")
    {"success": st.success, "warning": st.warning, "error": st.error}[kind](msg)

runs = core.get("/weekly-runs")
runs.sort(key=lambda r: (r["iso_year"], r["iso_week"], r.get("revision", 1)), reverse=True)
queued_week = st.session_state.get("poll_week")  # (year, week) just queued: refresh until that run finishes
if queued_week:
    mine = [r for r in runs if (r["iso_year"], r["iso_week"]) == queued_week]
    if time.time() > st.session_state.get("poll_until", 0) or (mine and mine[0]["status"] in TERMINAL):
        st.session_state.pop("poll_week")
        queued_week = None

# ---------------------------------------------------------------- controls
with st.container(border=True):
    c1, c2, c3 = st.columns([2.2, 1.6, 1.2])
    with c1:
        up = st.file_uploader(
            "Upload Play Store CSV",
            type="csv",
            help="Columns: date/at, rating/score, text/content. Rows containing PII are dropped.",
        )
        if up is not None and st.button("Upload Play Store CSV", key="upload"):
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
    try:
        data_weeks = core.get("/weekly-runs/review-weeks")
    except ApiError:
        data_weeks = []
    with_data = {(w["iso_year"], w["iso_week"]): w["reviews"] for w in data_weeks}
    if data_weeks:  # newest week that really has reviews, never an empty one
        default_week = (data_weeks[0]["iso_year"], data_weeks[0]["iso_week"])
    else:
        default_week = (runs[0]["iso_year"], runs[0]["iso_week"]) if runs else previous_week()
    with c2:
        year = st.number_input("ISO year", 2020, 2100, default_week[0], key="wk_year")
        week = st.number_input("ISO week", 1, 53, default_week[1], key="wk_week")
        if not data_weeks:
            st.caption("No reviews stored yet. Upload the Play Store CSV first.")
        elif (int(year), int(week)) in with_data:
            st.caption(f"{with_data[(int(year), int(week))]} reviews stored for this week.")
        else:
            lo, hi = data_weeks[-1], data_weeks[0]
            st.warning(
                f"No reviews for {week_code(int(year), int(week))}. Stored reviews cover "
                f"{week_code(lo['iso_year'], lo['iso_week'])} to {week_code(hi['iso_year'], hi['iso_week'])}."
            )
    with c3:
        st.write("")
        st.write("")
        if st.button("Run Weekly Loop", type="primary", width="stretch"):
            try:
                r = core.post("/weekly-runs", {"iso_year": int(year), "iso_week": int(week)})
                st.session_state["poll_until"] = time.time() + 900
                st.session_state["poll_week"] = (r["iso_year"], r["iso_week"])
                st.session_state["toast"] = (
                    "success",
                    f"Queued weekly loop job #{r['job_id']} for {week_code(r['iso_year'], r['iso_week'])}.",
                )
                st.rerun()
            except ApiError as e:
                st.error(f"Failed to queue weekly run: {e}")

if not runs:
    st.info(
        "No weekly runs yet. Upload a Play Store reviews CSV, then run the weekly loop to generate the first pulse."
    )
    if queued_week:
        st.caption("Queued: waiting for the worker to start the run…")
        st.fragment(run_every=4)(wait_for_first_run)()
    st.stop()

labels = {i: run_label(r) for i, r in enumerate(runs)}
pick = st.selectbox("Reporting period", list(labels), format_func=labels.get, label_visibility="collapsed")
polling = runs[pick]["status"] not in TERMINAL or bool(queued_week)
(st.fragment(run_every=4)(render_detail) if polling else st.fragment(render_detail))(runs[pick]["id"], polling)
