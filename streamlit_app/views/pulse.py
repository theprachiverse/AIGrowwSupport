"""Weekly Product Pulse: reviews -> themes -> pulse + canonical explainer -> approval gate.

Layout, top to bottom: page title, run controls (one card), the run being viewed (status, week, progress while it works),
four headline figures, then two columns: what the reviews say (themes) on the left, what needs a person (approvals), what is
asked again and again, and the explainer on the right, and finally the generated pulse as a document.
"""

import re
import time
from datetime import date, timedelta
from urllib.parse import urlparse

import streamlit as st
from streamlit_app import core, labels, theme
from streamlit_app.core import ApiError

me = core.identity()
approver = me is not None and me.role == "approver"

TERMINAL = {"awaiting_approval", "completed", "needs_attention", "failed"}
SHORT_STATUS = {
    "awaiting_approval": "Awaiting",
    "executed": "Executed",
    "needs_verification": "Verify",
    "rejected": "Rejected",
}  # list rows are narrow


def week_code(y: int, w: int) -> str:
    return f"{y}-W{w:02d}"


def run_label(r: dict) -> str:
    return f"Week {r['iso_week']}, {r['iso_year']}" + (
        f" · revision {r['revision']}" if r.get("revision", 1) > 1 else ""
    )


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
        return (
            ("All actions rejected", "err")
            if rejected == total
            else (f"{executed} executed · {rejected} rejected", "neutral")
        )
    return f"All {total} actions executed", "ok"


def display_status(run: dict, actions: list[dict]) -> str:
    """The backend leaves a run at `awaiting_approval` for good, even after every action was decided. For the screen, a run
    whose actions are all settled (executed or rejected) reads as completed. Nothing is written back."""
    if (
        run["status"] == "awaiting_approval"
        and actions
        and all(a["status"] in ("executed", "rejected") for a in actions)
    ):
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


def action_destination(a_type: str) -> tuple[str, str]:
    """(icon kind, where it goes) for a pending-action type, in words a person uses."""
    if a_type.startswith("GDOC"):
        return "google_doc", "Google Doc"
    if a_type.startswith("GMAIL"):
        return "gmail_draft", "Gmail"
    return "canonical", "Canonical explainers"


def run_numbers(detail: dict) -> dict:
    """The headline figures. The backend stores `reviews` (all reviews of the week), `clustered` (long enough to theme) and
    `short_excluded`; older rows may carry `reviews_analysed`, so it is read first."""
    stats = detail.get("stats") or {}
    themes = detail["themes"]
    total = int(stats.get("reviews") or 0)
    analysed = int(stats.get("reviews_analysed") or stats.get("clustered") or 0) or sum(
        t["review_count"] for t in themes
    )
    excluded = int(stats.get("short_reviews_excluded") or stats.get("short_excluded") or 0)
    return {"analysed": analysed, "total": total, "excluded": excluded}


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
            theme.quote(
                labels.text(r["text"]),
                f"RV-{r['id']} · {r['date']} · {'★' * int(r['rating'] or 0)}",
            )
            for r in rv["reviews"]
        )
        or '<div class="gw-muted">No reviews stored for this theme.</div>'
    )


def render_themes(detail: dict, analysed: int) -> None:
    themes = sorted(detail["themes"], key=lambda x: x["rank"])
    with st.container(key="panel_themes"):
        theme.panel_head(
            "Review themes",
            f"{analysed:,} reviews grouped by what they are about. The three highlighted themes feed the pulse."
            if analysed
            else "",
        )
        if not themes:
            st.caption("No themes were identified for this run.")
        top = max((t["review_count"] for t in themes), default=1)
        for t in themes:
            with st.container(key=f"trow_{t['id']}"):  # the hairline belongs to the whole row, button included
                c1, c2 = st.columns([8, 2], vertical_alignment="top")
                share = round(100 * t["review_count"] / analysed) if analysed else None
                c1.html(
                    theme.rank_row(
                        t["rank"],
                        t["label"],
                        t["review_count"],
                        top,
                        t["is_top3"],
                        share,
                        t.get("description") or "",
                    )
                )
                if c2.button(
                    "Trace",
                    key=f"trace_{t['id']}",
                    type="tertiary",
                    icon=":material/manage_search:",
                    help="Read the reviews behind this theme",
                ):
                    trace_theme(t)


def render_pulse(detail: dict) -> None:
    pulse, conf = detail.get("pulse"), detail.get("confusion")
    themes = sorted((t for t in detail["themes"] if t["is_top3"]), key=lambda x: x["rank"])
    with st.container(key="doc_pulse"):
        right = ""
        if pulse:
            right = theme.status_chip(pulse["status"], "Validated" if pulse["status"] == "validated" else None)
        theme.panel_head(
            f"Generated pulse · revision {detail['revision']}",
            "The one-page summary that goes to the growth team",
            right,
        )
        if not pulse:
            theme.empty(
                "hourglass_empty",
                "Not generated yet",
                "The pulse appears here when the run reaches that step.",
            )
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
                    + f'</div><span class="c">{t["review_count"]} reviews</span></div>'
                    for t in themes
                )
            )
        if conf:
            theme.section("Recurring confusion")
            st.html(
                f'<p style="font-size:15px;line-height:24px;margin:0 0 10px;max-width:46rem">{theme.esc(conf["statement"])}</p>'
            )
            ids = (conf.get("evidence_review_ids") or [])[:12]
            if ids:
                st.html(
                    '<span class="gw-meta">Evidence&nbsp;</span>'
                    + "".join(theme.chip(f"#RV-{i}", "neutral", mono=True) for i in ids)
                )
        if pulse["quotes"]:
            theme.section("What users said")
            st.html(
                "".join(
                    theme.quote(
                        f"“{labels.text(q['text'])}”",
                        f"RV-{q['review_id']} · {'★' * int(q['rating'] or 0)}",
                    )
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


def render_approvals_panel(detail: dict) -> None:
    actions = detail.get("actions") or []
    label, tone = approval_summary(actions)
    awaiting = sum(1 for a in actions if a["status"] == "awaiting_approval")
    with st.container(key="panel_approval_attn" if awaiting else "panel_approval"):
        theme.panel_head(
            "Approvals",
            "Nothing leaves GrowwAI until a person approves that exact action",
            theme.chip(label, tone, dot=True) if actions else "",
        )
        if not actions:
            st.caption("Actions are created once the pulse and explainer pass validation.")
        else:
            st.html(
                '<div class="gw-list">'
                + "".join(
                    theme.action_row(
                        action_destination(a["type"])[0],
                        labels.action(a["type"]),
                        action_destination(a["type"])[1],
                        theme.status_chip(a["status"], SHORT_STATUS.get(a["status"])),
                        first=i == 0,
                    )
                    for i, a in enumerate(actions)
                )
                + "</div>"
            )
        st.page_link(
            "views/approvals.py",
            label="Review and decide" if awaiting else "Open approvals",
            icon=":material/arrow_forward:",
            width="stretch",
        )


def render_repeated_panel(detail: dict, repeated: list[dict]) -> None:
    expl = detail.get("explainer")
    resolution, rtone = explainer_resolution(detail)
    with st.container(key="panel_repeated"):
        theme.panel_head(
            "Repeated support questions",
            "Factual questions asked 5 or more times this week",
        )
        if not repeated:
            st.caption(f"No single factual question reached 5 occurrences in week {detail['iso_week']}.")
        top = max((r["count"] for r in repeated), default=1)
        rows = sorted(repeated, key=lambda r: -r["count"])
        st.html(
            '<div class="gw-rank">'
            + "".join(
                theme.rank_row(
                    i + 1,
                    r["canonical_text"],
                    r["count"],
                    top,
                    i == 0,
                    plain=True,
                    unit="×",
                )
                for i, r in enumerate(rows)
            )
            + "</div>"
        )
        if expl:
            st.html(
                f'<div class="gw-link"><span class="lab">{theme.icon("auto_stories", size=17)}Answered by '
                f'<span class="gw-mono" style="font-size:12px">{theme.esc(expl.get("code") or "CE-" + str(expl["id"]))}</span></span>{theme.chip(resolution, rtone, dot=True)}</div>'
            )


def render_explainer_panel(detail: dict) -> None:
    expl = detail.get("explainer")
    with st.container(key="panel_explainer"):
        theme.panel_head(
            "Canonical explainer",
            expl["title"] if expl else "",
            theme.chip(expl.get("code") or f"CE-{expl['id']}", "neutral", mono=True) if expl else "",
        )
        if not expl:
            st.caption("No explainer was drafted for this run.")
            return
        st.html(theme.bullets([(b["text"], b.get("source_label") or "") for b in expl["bullets"]]))
        if expl["links"]:
            st.html(theme.link_list(expl["links"], host))


TREND_CHIP = {
    "growing": ("accent", "Growing"),
    "declining": ("", "Declining"),
    "stable": ("", "Stable"),
    "no_match": ("", "No match"),
}


def wow_rows_html(rows: list[dict]) -> str:
    """One line per theme: the trend, the name, the share now against last week, and how it was matched."""
    out = []
    for r in rows:
        cls, word = TREND_CHIP.get(r["trend"], ("", r["trend"]))
        if r["delta_points"] is None:
            nums = f"{r['share']:.0f}%"
            meta = f"{r['count']:,} reviews · no confident match with last week's themes, so no comparison is made"
        else:
            nums = f"{r['prev_share']:.0f}% → {r['share']:.0f}% ({r['delta_points']:+.1f} pts)"
            meta = f"{r['prev_count']:,} → {r['count']:,} reviews · matched to “{r['prev_label']}” ({r['match']})"
        out.append(
            f'<div class="gw-wow-row"><span class="gw-chip {cls}">{word}</span>'
            f'<div><div class="gw-wow-name">{theme.esc(r["label"])}</div><div class="gw-meta">{theme.esc(meta)}</div></div>'
            f'<div class="gw-wow-num">{theme.esc(nums)}</div></div>'
        )
    return "".join(out)


def wow_unavailable(res: dict, y: int, w: int) -> None:
    """The picked week cannot be compared: say why and what to do, never fill the gap."""
    code, state = week_code(y, w), res["state"]
    if state == "reviews_only":
        theme.notice(
            "warn",
            f"{code} has {res.get('reviews_stored', 0):,} reviews stored but was not analysed.",
        )
    elif state == "no_data":
        theme.notice("warn", f"No reviews or analysis for {code}.")
    elif state == "running":
        theme.notice(
            "info",
            f"{code} is still being analysed. This section updates when it finishes.",
            "spin",
        )
        return
    elif state == "not_finished":
        why = f" Reason: {theme.esc(res['reason'])}." if res.get("reason") else ""
        theme.notice(
            "err",
            f"The run for {code} did not finish, so it is not compared.{why} Open it under Reporting period.",
        )
        return
    elif state == "no_theme_data":
        theme.notice("warn", f"{code} has no saved theme data, so it cannot be compared.")
        return
    elif state == "not_before":
        theme.notice("info", "Pick a week before this one.")
        return
    else:
        theme.notice(
            "info",
            "No earlier week has been analysed yet, so there is nothing to compare.",
        )
        return
    if st.button(f"Prepare {code}", key=f"prep_{y}_{w}", icon=":material/edit_calendar:"):
        st.session_state["prepare_week"] = (
            y,
            w,
        )  # fills the year and week boxes above; nothing runs
        st.rerun()
    st.caption(
        "Preparing only fills the year and week boxes. Running a week uses model quota and adds four approval items for that week, "
        "so press Run weekly loop yourself when you want it."
    )


def render_changes(detail: dict) -> None:
    """What changed against another week. Reads two stored runs: no model call, nothing is run or written."""
    if detail["status"] not in ("awaiting_approval", "completed"):
        return
    try:
        auto = core.get(f"/weekly-runs/{detail['id']}/compare")
    except ApiError:
        return
    with st.container(key="panel_changes"):
        theme.panel_head(
            "What's changing this week?",
            "This week's themes against another week: share of themed reviews and review counts, matched by theme name.",
        )
        tags = {"analysed": "analysed", "reviews_only": "reviews stored, not analysed", "no_data": "no data",
                "running": "being analysed", "not_finished": "run did not finish"}  # fmt: skip
        opts = auto["options"]
        names = ["Auto: the last analysed week"] + [
            f"Week {o['iso_week']}, {o['iso_year']} · {tags.get(o['state'], o['state'])}" for o in opts
        ]
        pick = st.selectbox(
            "Compare with",
            range(len(names)),
            format_func=names.__getitem__,
            key=f"cmp_{detail['id']}",
        )
        res, y, w = auto, None, None
        if pick:
            y, w = opts[pick - 1]["iso_year"], opts[pick - 1]["iso_week"]
            res = core.get(f"/weekly-runs/{detail['id']}/compare", prev_year=y, prev_week=w)
        if res["state"] != "ok":
            pv = res.get("prev") or {"iso_year": y, "iso_week": w}
            if pv.get("iso_year"):
                wow_unavailable(res, pv["iso_year"], pv["iso_week"])
            else:
                theme.notice(
                    "info",
                    "No earlier week has been analysed yet, so there is nothing to compare.",
                )
            return
        p = res["prev"]
        skipped = res["skipped_weeks"]
        theme.notice(
            "info",
            f"Comparing week {res['iso_week']} ({theme.esc(theme.week_period(res['iso_year'], res['iso_week']))}) with week {p['iso_week']} "
            f"({theme.esc(theme.week_period(p['iso_year'], p['iso_week']))}). "
            + (
                "Skipped, not analysed: " + ", ".join(f"week {x['iso_week']}" for x in skipped) + "."
                if skipped and res["auto"]
                else ""
            ),
        )
        if res["biggest"]:
            theme.notice(
                "ok",
                f"<b>Biggest shift.</b> {theme.esc(res['biggest']['sentence'])}",
                "trending_up",
            )
        else:
            st.caption("No theme moved by 3 points and 3 reviews or more, so nothing is called a trend.")
        st.html(wow_rows_html(res["rows"]))
        if res["not_matched_last_week"]:
            st.caption("Last week's themes with no match this week: " + "; ".join(res["not_matched_last_week"]) + ".")
        if res["low_volume"]:
            st.caption("One of the two weeks has few themed reviews, so small shifts are not reliable.")
        if res.get("matching_limited"):
            st.caption("Matching used exact theme names only, so some themes may be unmatched.")


def overview_html(rows: list[dict], selected_run: int | None) -> str:
    """Bars of the share of themed reviews that are not praise (from zero), one per analysed week, the week picked below highlighted.
    Every figure is stored data; a week without a rating shows a dash."""
    shares = [r["issue_share"] or 0.0 for r in rows]
    top = max(max(shares, default=0.0) * 1.25, 20.0)  # a scale from zero with headroom, so small moves do not look big
    cols = []
    for r, share in zip(rows, shares, strict=True):
        star = f"{r['avg_rating']:.1f} ★" if r.get("avg_rating") else "–"
        tip = (
            f"Week {r['iso_week']}: {r['issue_reviews']:,} of {r['themed_reviews']:,} themed reviews are about issues."
            + (f" Biggest: {r['top_issue']} ({r['top_issue_reviews']:,})." if r.get("top_issue") else "")
        )
        cols.append(
            f'<div class="gw-ov-col{" on" if r["run_id"] == selected_run else ""}" title="{theme.esc(tip)}">'
            f'<div class="gw-ov-val">{share:.0f}%</div>'
            f'<div class="gw-ov-bar"><i style="height:{max(4.0, 100.0 * share / top):.0f}%"></i></div>'
            f'<div class="gw-ov-wk">W{r["iso_week"]}</div>'
            f'<div class="gw-ov-sub">{r["themed_reviews"]:,} reviews</div><div class="gw-ov-sub">{star}</div></div>'
        )
    return f'<div class="gw-ov" style="--n:{len(rows)}">{"".join(cols)}</div>'


def render_overview(selected_run: int | None) -> None:
    """The weeks at a glance, above the controls: how much of each week's feedback is about issues, from stored runs only."""
    try:
        rows = core.get("/weekly-runs/overview", weeks=8)
    except ApiError:
        return
    if len(rows) < 2:
        return  # one week is not a trend
    with st.container(key="panel_overview"):
        first, last = rows[0], rows[-1]
        move = (last["issue_share"] or 0.0) - (first["issue_share"] or 0.0)
        theme.panel_head(
            "Weeks at a glance",
            f"Share of each week's themed reviews that are about issues, not praise. Week {first['iso_week']} to week "
            f"{last['iso_week']}: {first['issue_share']:.0f}% to {last['issue_share']:.0f}% ({move:+.1f} pts). "
            "The highlighted bar is the week shown below; hover a bar for the biggest issue.",
        )
        st.html(overview_html(rows, selected_run))


@st.dialog("Generate a new revision?")
def new_revision_dialog(detail: dict) -> None:
    y, w, rev = detail["iso_year"], detail["iso_week"], detail["revision"]
    st.write(
        f"This runs the weekly loop again for week {w}, {y} and saves it as revision {rev + 1}. "
        "The reviews already stored for that week are reused."
    )
    st.markdown(
        "- It uses model quota (about 10-15k tokens on the free tier).\n"
        "- It drafts a new pulse and explainer and adds four new approval items.\n"
        f"- Revision {rev} stays as it is; nothing is sent or published until a person approves."
    )
    a, b = st.columns(2)
    if b.button("Generate revision", type="primary", width="stretch", key=f"rev_go_{detail['id']}"):
        try:
            r = core.post("/weekly-runs", {"iso_year": y, "iso_week": w, "force": True})
        except ApiError as e:
            st.error(f"Could not queue the revision: {e}")
            return
        st.session_state["poll_until"] = time.time() + 900
        st.session_state["poll_week"] = (r["iso_year"], r["iso_week"])
        st.session_state["toast"] = ("success", f"Started revision {rev + 1} for {week_code(y, w)}.")
        st.rerun()
    if a.button("Cancel", width="stretch", key=f"rev_no_{detail['id']}"):
        st.rerun()


def render_detail(run_id: int, polling: bool) -> None:
    """Runs as a fragment. While the run is working it refreshes itself every 4 s without greying out the page."""
    detail = core.get(f"/weekly-runs/{run_id}")
    if polling and detail["status"] in TERMINAL:
        st.session_state.pop("poll_week", None)
        st.rerun()  # finished: leave polling mode and refresh the sidebar counts
    actions = detail.get("actions") or []
    rev = f" · revision {detail['revision']}" if detail["revision"] > 1 else ""
    can_revise = approver and detail["status"] in TERMINAL
    bar, act = st.columns([5, 1.6], vertical_alignment="center") if can_revise else (st.container(), None)
    with bar:
        theme.run_bar(
            theme.status_chip(display_status(detail, actions)),
            f"Week {detail['iso_week']}, {detail['iso_year']}",
            theme.week_period(detail["iso_year"], detail["iso_week"]) + rev,
        )
    if act is not None and act.button(
        "New revision",
        key=f"rev_{detail['id']}",
        icon=":material/autorenew:",
        width="stretch",
        help="Run this week again and save it as a new revision (approver only; uses model quota)",
    ):
        new_revision_dialog(detail)
    if detail["attention_reason"]:
        theme.notice("err", f"<b>Needs attention.</b> {theme.esc(detail['attention_reason'])}")
    if detail["status"] not in TERMINAL:
        theme.stepper(detail.get("step"))
        done = labels.step(detail.get("step")).lower() if detail.get("step") else "none yet"
        theme.notice(
            "info",
            f"<b>Running.</b> Last step finished: {theme.esc(done)}. This section refreshes by itself.",
            "spin",
        )

    themes = detail["themes"]
    repeated = detail.get("repeated_questions") or []
    awaiting = sum(1 for a in actions if a["status"] == "awaiting_approval")
    n = run_numbers(detail)
    analysed = n["analysed"]
    top3 = sum(t["review_count"] for t in themes if t["is_top3"])
    reviews_hint = (
        f"{n['excluded']:,} of {n['total']:,} too short to theme"
        if n["excluded"] and n["total"]
        else "Play Store, this week"
    )

    theme.stats(
        [
            {
                "label": "Reviews analysed",
                "value": f"{analysed:,}",
                "hint": reviews_hint,
            },
            {
                "label": "Themes identified",
                "value": len(themes),
                "hint": f"Top 3 cover {round(100 * top3 / analysed)}% of reviews"
                if analysed and top3
                else "Ranked by review volume",
            },
            {
                "label": "Recurring questions",
                "value": len(repeated),
                "hint": "Asked 5+ times in support",
            },
            {
                "label": "Pending approvals",
                "value": awaiting,
                "tone": "warn" if awaiting else "",
                "hint": f"of {len(actions)} actions this week" if actions else "No actions yet",
            },
        ]
    )

    render_changes(detail)

    with st.container(key="split"):
        left, right = st.columns([7, 5], gap="large")
        with left:
            render_themes(detail, analysed)
            render_explainer_panel(detail)
        with right:
            render_approvals_panel(detail)
            render_repeated_panel(detail, repeated)
    render_pulse(detail)


theme.header(
    "Weekly Product Pulse",
    "What Play Store reviews and support questions say this week, as a one-page pulse and an explainer that a person approves",
)
theme.toast_from_state()
overview_slot = st.container()  # filled below, once the week to highlight is known, but drawn above the controls

runs = core.get("/weekly-runs")
runs.sort(key=lambda r: (r["iso_year"], r["iso_week"], r.get("revision", 1)), reverse=True)
queued_week = st.session_state.get("poll_week")  # (year, week) just queued: refresh until that run finishes
if queued_week:
    mine = [r for r in runs if (r["iso_year"], r["iso_week"]) == queued_week]
    if time.time() > st.session_state.get("poll_until", 0) or (mine and mine[0]["status"] in TERMINAL):
        st.session_state.pop("poll_week")
        queued_week = None

# ---------------------------------------------------------------- controls: which run to view, and which week to run
try:
    data_weeks = core.get("/weekly-runs/review-weeks")
except ApiError:
    data_weeks = []
with_data = {(w["iso_year"], w["iso_week"]): w["reviews"] for w in data_weeks}
default_week = previous_week()  # the last full ISO week

with st.container(key="bar_run"):
    c_pick, c_y, c_w, c_up, c_run = st.columns([3.2, 1.05, 1.05, 1.5, 1.8], vertical_alignment="bottom")
    run_names = {i: run_label(r) for i, r in enumerate(runs)}
    # open on the newest week that finished: the newest run can be one that failed and has no themes or pulse to show
    first_done = next((i for i, r in enumerate(runs) if r["status"] in ("awaiting_approval", "completed")), 0)
    queued_idx = next(
        (i for i, r in enumerate(runs) if queued_week and (r["iso_year"], r["iso_week"]) == queued_week), None
    )
    pick = (
        c_pick.selectbox(
            "Reporting period",
            list(run_names),
            format_func=run_names.get,
            index=queued_idx if queued_idx is not None else first_done,
        )
        if runs
        else c_pick.selectbox("Reporting period", ["No runs yet"], disabled=True)
    )
    prep = st.session_state.pop(
        "prepare_week", None
    )  # set by "Prepare week N" in the comparison; applied before the boxes exist
    if prep:
        st.session_state["wk_year"], st.session_state["wk_week"] = prep
    year = c_y.number_input("Year to run", 2020, 2100, default_week[0], key="wk_year")
    week = c_w.number_input("Week to run", 1, 53, default_week[1], key="wk_week")
    with c_up.popover("Upload CSV", icon=":material/upload_file:", width="stretch"):
        st.caption(
            "Optional: use your own Play Store export instead of reading the public page. Columns: date/at, rating/score, text/content. Rows containing PII are dropped."
        )
        up = st.file_uploader(
            "Play Store CSV",
            type="csv",
            label_visibility="collapsed",
            key="reviews_csv",
        )
        if up is not None and st.button("Import reviews", key="upload", type="primary", width="stretch"):
            try:
                r = core.post(
                    "/weekly-runs/upload",
                    files={"file": (up.name, up.getvalue(), "text/csv")},
                )
                newest = core.get("/weekly-runs/review-weeks")
                if newest:  # point the week pickers at data that exists
                    st.session_state["wk_year"], st.session_state["wk_week"] = (
                        newest[0]["iso_year"],
                        newest[0]["iso_week"],
                    )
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
        f"The loop for {week_code(int(year), int(week))} will reuse the {stored:,} reviews already stored for that week."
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
        theme.notice("info", "Queued. Waiting for the worker to start the run.", "spin")
        st.fragment(run_every=4)(wait_for_first_run)()
    st.stop()

with overview_slot:
    render_overview(runs[pick]["id"])

polling = runs[pick]["status"] not in TERMINAL or bool(queued_week)
(st.fragment(run_every=4)(render_detail) if polling else st.fragment(render_detail))(runs[pick]["id"], polling)
