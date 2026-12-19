"""Canonical Explainers: the facts-only answers the response loop reuses instead of searching fresh."""

import streamlit as st
from streamlit_app import core, theme
from streamlit_app.core import ApiError

TABS = [
    ("published", "Published"),
    ("pending_approval", "Pending Approval"),
    ("draft", "Draft"),
    ("retired", "Retired"),
    ("rejected", "Rejected"),
]
me = core.identity()
approver = me is not None and me.role == "approver"

theme.header(
    "Canonical Explainers", "Approved, facts-only explainers the support agent reuses instead of searching fresh"
)
if "toast" in st.session_state:
    kind, msg = st.session_state.pop("toast")
    {"success": st.success, "warning": st.warning, "error": st.error}[kind](msg)

allx = core.get("/explainers")
by = {k: [e for e in allx if e["status"] == k] for k, _ in TABS}
tabs = st.tabs([f"{label} ({len(by[k])})" for k, label in TABS])
for (key, _), tab in zip(TABS, tabs, strict=True):
    with tab:
        if not by[key]:
            st.info(
                "No explainers in this state yet. A published explainer appears here once its approval is executed."
            )
        for e in by[key]:
            with st.container(border=True):
                st.markdown(
                    f'<div class="gw-q">{theme.esc(e["title"])}</div>'
                    + (theme.chip(e["code"], "secondary") if e.get("code") else "")
                    + theme.chip(
                        e["status"].replace("_", " ").title(), "primary" if e["status"] == "published" else "neutral"
                    )
                    + theme.chip(f"reused {e['times_reused']}×", "neutral")
                    + (
                        f'<span class="gw-meta"> published {theme.esc(theme.fmt_dt(e["published_at"]))}</span>'
                        if e.get("published_at")
                        else ""
                    ),
                    unsafe_allow_html=True,
                )
                for b in e["bullets"]:
                    st.markdown(f"- {b['text']}")
                for u in e["links"]:
                    st.markdown(f"[{u}]({u})")
                if e.get("recent_usages"):
                    with st.expander(f"Recent reuse ({len(e['recent_usages'])})"):
                        for u in e["recent_usages"]:
                            st.markdown(f"- “{u['question_text']}” · similarity {u['similarity']:.2f}")
                with st.expander("Inspect Sources"):
                    try:
                        for c in core.get("/claims", explainer_id=e["id"]):
                            st.markdown(f"**{c['text']}**")
                            if c.get("source_url"):
                                st.markdown(
                                    f"[{c.get('source_title') or c['source_url']}]({c['source_url']}) · last updated {c.get('as_of') or 'n/a'}"
                                )
                    except ApiError as err:
                        st.warning(str(err))
                if e["status"] == "published" and approver:
                    with st.form(f"retire_{e['id']}", border=False):
                        why = st.text_input(
                            "Reason for retiring", key=f"why_{e['id']}", placeholder="Reason (required)"
                        )
                        if st.form_submit_button("Confirm Retire"):
                            if not why.strip():
                                st.error("Give a reason.")
                            else:
                                try:
                                    core.post(f"/explainers/{e['id']}/retire", {"reason": why.strip()})
                                    st.session_state["toast"] = (
                                        "success",
                                        "Explainer retired: the support agent stops reusing it.",
                                    )
                                    st.rerun()
                                except ApiError as err:
                                    st.error(f"Failed to retire explainer: {err}")
                if e.get("retired_reason"):
                    st.caption(f"Retired: {e['retired_reason']}")
