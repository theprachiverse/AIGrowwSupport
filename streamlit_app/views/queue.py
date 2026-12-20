"""Support Queue: investor questions, their cited drafts, reviewer flags, and the human decision."""

import re
from urllib.parse import urlparse

import streamlit as st
from streamlit_app import core, labels, theme
from streamlit_app.core import ApiError

STATUSES = ["queued", "ready", "flagged", "approved", "rejected"]
TABS = [("all", "All"), ("ready", "Ready"), ("flagged", "Flagged"), ("approved", "Approved"), ("rejected", "Rejected")]
ROUTE_FILTERS = [
    "all",
    "FACTUAL_LOOKUP",
    "CANONICAL_REUSE",
    "REFUSE_ADVICE",
    "REFUSE_ACCOUNT",
    "OUT_OF_DOMAIN",
    "APP_TROUBLE",
    "FALLBACK",
]


def route_filter_label(key: str) -> str:
    return "All routes" if key == "all" else "Fallback" if key == "FALLBACK" else labels.route(key)


PAGE = 20

me = core.identity()


def load() -> list[dict]:
    out: list[dict] = []
    for s in STATUSES:
        out += core.get("/queue", status=s)
    return out


def item_status(i: dict) -> str:
    return i["draft"]["status"] if i["draft"] else "queued"


def done(msg: str, kind: str = "success") -> None:
    st.session_state["toast"] = (kind, msg)
    st.rerun()


def sentences(text: str) -> int:
    t = re.sub(r"(\d)\.(\d)", r"\1·\2", text.strip())
    return len([p for p in re.split(r"[.!?]+(?:\s+|$)", t) if p.strip()])


def host(url: str) -> str:
    try:
        return (urlparse(url).netloc + urlparse(url).path).removeprefix("www.").rstrip("/")
    except ValueError:
        return url


def card(i: dict) -> None:
    q, d, flags = i["question"], i["draft"], i["flags"]
    with st.container(key=f"card_{q['id']}"):
        chips = theme.route_chip(d["route"], d.get("explainer_code")) if d else ""
        seen: set[str] = set()
        flag_chips = ""
        for f in flags:  # one chip per distinct flag, worded for people (never the flag code)
            if f["code"] not in seen:
                seen.add(f["code"])
                flag_chips += theme.flag_chip(f)
        if q.get("pii_redacted") and "pii_redacted" not in seen:
            flag_chips += theme.chip(labels.flag("pii_redacted"), "warn")
        theme.card_head(
            f'{chips}<span class="gw-meta">#{q["id"]} · {theme.esc(theme.ago(q.get("received_at")))}</span>',
            theme.status_chip(item_status(i)),
        )
        st.html(
            f'<div class="gw-q" style="margin-top:-6px">{theme.esc(labels.text(q["text"]))}</div>'
            + (f'<div class="gw-flags">{flag_chips}</div>' if flag_chips else "")
        )
        if not d:
            theme.notice("info", "Drafting: the agents are retrieving and checking sources…", "autorenew")
            return
        label = "Compliance refusal draft" if d["route"].startswith("REFUSE") else "AI reply draft"
        verified = labels.VERIFIED.get(d["route"], "")
        tone = "ok" if verified and d["status"] != "flagged" else "warn" if d["status"] == "flagged" else ""
        link = (
            f'<a href="{theme.esc(d["citation_url"])}" target="_blank" rel="noopener noreferrer">{theme.icon("verified", size=14)} {theme.esc(host(d["citation_url"]))}</a>'
            if d.get("citation_url")
            else '<span class="gw-faint">No citation</span>'
        )
        st.html(
            f'<div class="gw-draft {tone}"><div class="lab"><span class="gw-eyebrow">{label}{f" · v{d['version']}" if d.get("version", 1) > 1 else ""}</span>'
            + (
                f'<span class="ok">{theme.icon("verified", fill=True, size=15)}{theme.esc(verified)}</span>'
                if verified
                else ""
            )
            + f"</div>{theme.esc(labels.text(d['body']))}</div>"
            f'<div class="gw-foot"><span>{link}</span><span>{theme.esc(d.get("footer", ""))}</span></div>'
        )
        c1, c2 = st.columns(2)
        with c1, st.expander("Agent Routing Trace"):
            theme.agent_trace(d.get("routing_note"))
        with c2, st.expander("Inspect Sources"):
            try:
                claims = core.get("/claims", draft_id=d["id"])
            except ApiError as e:
                claims = []
                st.warning(str(e))
            if not claims:
                st.caption("No factual claims were recorded for this reply (refusals and fixed replies make none).")
            for c in claims:
                st.markdown(f"**{c['text']}**")
                if c.get("chunk_text"):
                    st.caption(f"“{c['chunk_text'][:400]}”")
                if c.get("source_url"):
                    st.markdown(
                        f"[{c.get('source_title') or c['source_url']}]({c['source_url']}) · last updated {c.get('as_of') or 'n/a'}"
                    )
        if d["status"] in ("ready", "flagged"):
            key = f"d{d['id']}"
            with st.container(
                key=f"foot_{key}"
            ):  # one decision bar: what was checked on the left, the three actions on the right
                m, a, b, c = st.columns([4.6, 1.05, 1.25, 1.6], vertical_alignment="center")
                m.html(
                    f'<div class="gw-meta" style="display:flex;align-items:center;gap:6px">{theme.icon("task_alt", size=16)}'
                    f"{sentences(d['body'])} of 3 sentences · {'1' if d.get('citation_url') else '0'} of 1 citation · PII clean</div>"
                )
                if c.button("Approve draft", key=f"ap_{key}", type="primary", width="stretch"):
                    try:
                        core.post(f"/drafts/{d['id']}/approve")
                        done(f"Draft for question #{q['id']} approved.")
                    except ApiError as e:
                        st.error(f"Approval failed: {e}")
                if b.button("Edit draft", key=f"ed_{key}", width="stretch"):
                    st.session_state[f"edit_{key}"] = not st.session_state.get(f"edit_{key}", False)
                if a.button("Reject", key=f"rj_{key}", type="tertiary", width="stretch"):
                    st.session_state[f"rej_{key}"] = not st.session_state.get(f"rej_{key}", False)
            if st.session_state.get(f"edit_{key}"):
                with st.form(f"form_edit_{key}", border=False):
                    new = st.text_area("Edit reply (re-checked by the validators on save)", d["body"], height=120)
                    if st.form_submit_button("Save edit", type="primary"):
                        try:
                            res = core.api("PATCH", f"/drafts/{d['id']}", json_body={"body": new})
                            st.session_state[f"edit_{key}"] = False
                            done(
                                "Edit saved."
                                + (" Warnings: " + "; ".join(res.get("warnings", [])) if res.get("warnings") else ""),
                                "warning" if res.get("warnings") else "success",
                            )
                        except ApiError as e:
                            st.error(f"Edit failed: {e}")
            if st.session_state.get(f"rej_{key}"):
                with st.form(f"form_rej_{key}", border=False):
                    why = st.text_input("Reason for rejecting", placeholder="Reason (required)")
                    if st.form_submit_button("Confirm reject"):
                        if not why.strip():
                            st.error("Give a reason.")
                        else:
                            try:
                                core.post(f"/drafts/{d['id']}/reject", {"reason": why.strip()})
                                done(f"Draft for question #{q['id']} rejected.")
                            except ApiError as e:
                                st.error(f"Rejection failed: {e}")


def render_list(show: str, route: str, query: str) -> None:
    """Runs as a fragment: while questions are still being drafted only this list refreshes (every 4 s), so the form,
    filters and buttons elsewhere on the page stay usable."""
    items = load()
    still = sum(1 for i in items if i["draft"] is None)
    prev = st.session_state.get("queued_n")
    st.session_state["queued_n"] = still
    if prev is not None and still < prev:  # a draft just landed: refresh the stats and the sidebar counts too
        st.rerun()
    q = query.strip().lower()

    def keep(i: dict) -> bool:
        d = i["draft"]
        ok_s = show == "all" or item_status(i) == show
        ok_r = route == "all" or (
            d and (d["route"] == route or (route == "FALLBACK" and d["route"].startswith("FALLBACK")))
        )
        ok_q = (
            not q
            or q in i["question"]["text"].lower()
            or (
                d
                and (
                    q in d["body"].lower()
                    or q in (d.get("explainer_code") or "").lower()
                    or q in labels.route(d["route"]).lower()
                )
            )
        )
        return bool(ok_s and ok_r and ok_q)

    shown = [i for i in items if keep(i)]
    shown.sort(key=lambda i: i["question"]["id"], reverse=True)
    if not shown:
        theme.empty("inbox", "No questions match", "Submit one above, or change the filters.")
    limit = st.session_state.get("queue_limit", PAGE)
    for i in shown[:limit]:
        card(i)
    if len(shown) > limit and st.button(f"Show more ({len(shown) - limit} more)"):
        st.session_state["queue_limit"] = limit + PAGE
        st.rerun()


theme.header("Support Queue", "Review AI-drafted responses grounded in official AMC, AMFI, SEBI & Groww sources")
theme.toast_from_state()

with st.container(key="bar_ask"):  # the composer: the one place a person adds a question
    st.html('<div class="gw-eyebrow">Ask a question</div>')
    with st.form("ask", clear_on_submit=True, border=False):
        c1, c2 = st.columns([8, 1.3], vertical_alignment="center")
        text = c1.text_input(
            "Ask / test investor question",
            placeholder="Ask or test an investor question, for example: exit load on a flexi cap fund, SIP and KYC…",
            label_visibility="collapsed",
        )
        if c2.form_submit_button("Submit", type="primary", width="stretch"):
            if len(text.strip()) < 3:
                st.error("Type at least 3 characters.")
            else:
                try:
                    r = core.post("/questions", {"text": text.strip()})
                    done(
                        f"Question #{r['id']} submitted. The PII firewall masked sensitive identifiers before processing."
                        if r["pii_redacted"]
                        else f"Question #{r['id']} submitted to the agentic support pipeline.",
                        "warning" if r["pii_redacted"] else "success",
                    )
                except ApiError as e:
                    st.error(f"Submit failed: {e}")
items = load()
n_drafted = [i for i in items if i["draft"]]
reuse = (
    round(100 * sum(1 for i in n_drafted if i["draft"]["route"] == "CANONICAL_REUSE") / len(n_drafted))
    if n_drafted
    else 0
)
flagged = sum(1 for i in items if i["draft"] and i["draft"]["status"] == "flagged")
pending = sum(1 for i in items if i["draft"] is None or i["draft"]["status"] in ("ready", "flagged"))
theme.stats(
    [
        {
            "label": "Pending review",
            "value": pending,
            "hint": "Drafts waiting for a decision",
            "tone": "warn" if pending else "",
        },
        {"label": "Canonical reuse rate", "value": f"{reuse}%", "hint": "Answered from approved explainers"},
        {
            "label": "Flagged for compliance",
            "value": flagged,
            "hint": "Need a closer look",
            "tone": "err" if flagged else "",
        },
        {
            "label": "PII redacted",
            "value": sum(1 for i in items if i["question"].get("pii_redacted")),
            "hint": "Masked before any model saw it",
        },
    ]
)

counts = {"all": len(items)}
for i in items:
    counts[item_status(i)] = counts.get(item_status(i), 0) + 1
# The status tabs get a row of their own: five labels with counts do not fit a third of the page.
show = (
    st.segmented_control(
        "Status",
        [t[0] for t in TABS],
        default="all",
        format_func=lambda k: f"{dict(TABS)[k]}  {counts.get(k, 0)}",
        label_visibility="collapsed",
    )
    or "all"
)
f2, f3, f4 = st.columns([1.4, 3, 1.6])
route = f2.selectbox("Route", ROUTE_FILTERS, format_func=route_filter_label, label_visibility="collapsed")
query = f3.text_input("Search", placeholder="Search questions or CE codes…", label_visibility="collapsed")
with f4:
    with st.popover("Import CSV", icon=":material/upload_file:", width="stretch"):
        f = st.file_uploader("CSV with a 'question' column (max 200 rows)", type="csv")
        if f is not None and st.button("Import CSV", type="primary"):
            try:
                r = core.post("/questions/import", files={"file": (f.name, f.getvalue(), "text/csv")})
                done(f"Imported {r['created']} questions ({r['skipped']} skipped).")
            except ApiError as e:
                st.error(f"Import failed: {e}")

# Poll only while something is still being drafted; otherwise a static fragment (no timer).
(st.fragment(run_every=4)(render_list) if any(i["draft"] is None for i in items) else st.fragment(render_list))(
    show, route, query
)
