"""Support Queue: investor questions, their cited drafts, reviewer flags, and the human decision."""

import streamlit as st
from streamlit_app import core, theme
from streamlit_app.core import ApiError

STATUSES = ["queued", "ready", "flagged", "approved", "rejected"]
TABS = [("all", "All"), ("ready", "Ready"), ("flagged", "Flagged"), ("approved", "Approved"), ("rejected", "Rejected")]
ROUTES = {"all": "All Routes", "FACTUAL_LOOKUP": "Factual Lookup", "CANONICAL_REUSE": "Canonical Reuse",
          "REFUSE_ADVICE": "Refuse Advice", "FALLBACK": "Fallback"}  # fmt: skip
PAGE = 20

me = core.identity()
can_decide = me is not None and me.role in ("approver", "support")  # drafts: both roles may decide (API enforces it)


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


def card(i: dict) -> None:
    q, d, flags = i["question"], i["draft"], i["flags"]
    with st.container(border=True):
        chips = ""
        if d:
            chips += theme.route_chip(d["route"], d.get("explainer_code")) + theme.status_chip(d["status"])
        else:
            chips += theme.status_chip("queued")
        seen: set[tuple[str, str]] = set()
        for f in flags:  # one chip per distinct flag
            if (f["code"], f["message"]) not in seen:
                seen.add((f["code"], f["message"]))
                chips += theme.chip(
                    f"{f['code']}: {f['message']}", "error" if f.get("layer") in ("validator", "guard") else "warning"
                )
        if q.get("pii_redacted") and not any(c == "pii_redacted" for c, _ in seen):
            chips += theme.chip("PII removed from question", "warning")
        st.markdown(
            f'<div class="gw-meta">Question #{q["id"]} · {theme.esc(theme.fmt_dt(q.get("received_at")))}</div>'
            f'<div class="gw-q">{theme.esc(q["text"])}</div>{chips}',
            unsafe_allow_html=True,
        )
        if not d:
            st.markdown(
                '<div class="gw-meta">Drafting: the agents are retrieving and checking sources…</div>',
                unsafe_allow_html=True,
            )
            return
        link = (
            f'<a href="{theme.esc(d["citation_url"])}" target="_blank">{theme.esc(d["citation_url"])}</a>'
            if d.get("citation_url")
            else ""
        )
        st.markdown(
            f'<div class="gw-draft">{theme.esc(d["body"])}</div>'
            f'<div class="gw-foot">Source: {link}<br>{theme.esc(d.get("footer", ""))}</div>',
            unsafe_allow_html=True,
        )
        c1, c2 = st.columns(2)
        with c1, st.expander("Agent Routing Trace"):
            st.write(d.get("routing_note") or "No routing note.")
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
            a, b, c = st.columns([1, 1, 1])
            if a.button("Approve", key=f"ap_{key}", type="primary", width="stretch"):
                try:
                    core.post(f"/drafts/{d['id']}/approve")
                    done(f"Draft for question #{q['id']} approved.")
                except ApiError as e:
                    st.error(f"Approval failed: {e}")
            if b.button("Edit", key=f"ed_{key}", width="stretch"):
                st.session_state[f"edit_{key}"] = not st.session_state.get(f"edit_{key}", False)
            if c.button("Reject", key=f"rj_{key}", width="stretch"):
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
    if prev is not None and still < prev:  # a draft just landed: refresh the KPIs and the sidebar counts too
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
                and (q in d["body"].lower() or q in (d.get("explainer_code") or "").lower() or q in d["route"].lower())
            )
        )
        return bool(ok_s and ok_r and ok_q)

    shown = [i for i in items if keep(i)]
    shown.sort(key=lambda i: i["question"]["id"], reverse=True)
    if not shown:
        st.info("No questions match. Submit one above, or change the filters.")
    limit = st.session_state.get("queue_limit", PAGE)
    for i in shown[:limit]:
        card(i)
    if len(shown) > limit and st.button(f"Show more ({len(shown) - limit} more)"):
        st.session_state["queue_limit"] = limit + PAGE
        st.rerun()


theme.header("Support Queue", "Review AI-drafted responses grounded in official AMC, AMFI, SEBI & Groww sources")

if "toast" in st.session_state:
    kind, msg = st.session_state.pop("toast")
    {"success": st.success, "warning": st.warning, "error": st.error}[kind](msg)

with st.form("ask", clear_on_submit=True, border=False):
    c1, c2 = st.columns([5, 1])
    text = c1.text_input(
        "Ask / Test Investor Question",
        placeholder="Ask or test an investor question (e.g., exit load, SIP KYC)...",
        label_visibility="collapsed",
    )
    if c2.form_submit_button("Submit", type="primary", width="stretch"):
        if len(text.strip()) < 3:
            st.error("Type at least 3 characters.")
        else:
            try:
                r = core.post("/questions", {"text": text.strip()})
                done(
                    f"Question #{r['id']} submitted — PII Firewall masked sensitive identifiers before processing."
                    if r["pii_redacted"]
                    else f"Question #{r['id']} submitted to the agentic support pipeline.",
                    "warning" if r["pii_redacted"] else "success",
                )
            except ApiError as e:
                st.error(f"Submit failed: {e}")
with st.expander("Import questions from CSV"):
    f = st.file_uploader("CSV with a 'question' column (max 200 rows)", type="csv", label_visibility="collapsed")
    if f is not None and st.button("Import CSV"):
        try:
            r = core.post("/questions/import", files={"file": (f.name, f.getvalue(), "text/csv")})
            done(f"Imported {r['created']} questions ({r['skipped']} skipped).")
        except ApiError as e:
            st.error(f"Import failed: {e}")

items = load()
n_drafted = [i for i in items if i["draft"]]
k = st.columns(4)
theme.kpi(
    k[0],
    "Pending Review",
    sum(1 for i in items if i["draft"] is None or i["draft"]["status"] in ("ready", "flagged")),
    "⏳",
)
theme.kpi(
    k[1],
    "Canonical Reuse Rate",
    f"{round(100 * sum(1 for i in n_drafted if i['draft']['route'] == 'CANONICAL_REUSE') / len(n_drafted)) if n_drafted else 0}%",
    "🔗",
)
theme.kpi(
    k[2],
    "Flagged for Compliance",
    sum(1 for i in items if i["draft"] and i["draft"]["status"] == "flagged"),
    "⚠️",
    "error",
)
theme.kpi(k[3], "PII Redacted", sum(1 for i in items if i["question"].get("pii_redacted")), "🛡️", "primary")

counts = {"all": len(items)}
for i in items:
    counts[item_status(i)] = counts.get(item_status(i), 0) + 1
st.write("")
# The status tabs get a full-width row of their own: five labels with counts do not fit a third of the page
# (the last one, "Rejected", used to be clipped).
show = (
    st.segmented_control(
        "Status",
        [t[0] for t in TABS],
        default="all",
        format_func=lambda k: f"{dict(TABS)[k]} {counts.get(k, 0)}",
        label_visibility="collapsed",
    )
    or "all"
)
f2, f3 = st.columns([1.4, 3])
route = f2.selectbox("Route", list(ROUTES), format_func=ROUTES.get, label_visibility="collapsed")
query = f3.text_input("Search", placeholder="Search questions or CE codes...", label_visibility="collapsed")

# Poll only while something is still being drafted; otherwise a static fragment (no timer).
(st.fragment(run_every=4)(render_list) if any(i["draft"] is None for i in items) else st.fragment(render_list))(
    show, route, query
)
