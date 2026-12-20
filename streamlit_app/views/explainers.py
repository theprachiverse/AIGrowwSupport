"""Canonical Explainers: the facts-only answers the response loop reuses instead of searching fresh."""

import streamlit as st
from streamlit_app import core, theme
from streamlit_app.core import ApiError

TABS = [
    ("published", "Published"),
    ("pending_approval", "Pending approval"),
    ("draft", "Draft"),
    ("retired", "Retired"),
    ("rejected", "Rejected"),
]
me = core.identity()
approver = me is not None and me.role == "approver"

theme.header(
    "Canonical Explainers", "Approved, facts-only explainers the support agent reuses instead of searching fresh"
)
theme.toast_from_state()

allx = core.get("/explainers")
by = {k: [e for e in allx if e["status"] == k] for k, _ in TABS}
tabs = st.tabs([f"{label}  {len(by[k])}" for k, label in TABS])
for (key, _), tab in zip(TABS, tabs, strict=True):
    with tab:
        if not by[key]:
            theme.empty(
                "auto_stories",
                "No explainers in this state yet",
                "A published explainer appears here once its approval is executed.",
            )
        for e in by[key]:
            with st.container(key=f"card_e{e['id']}_{key}"):
                code = theme.chip(e["code"], "info", mono=True) if e.get("code") else ""
                when = (
                    f'<span class="gw-meta">Published {theme.esc(theme.fmt_dt(e["published_at"]))}</span>'
                    if e.get("published_at")
                    else ""
                )
                theme.card_head(
                    f'<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">{code}{when}</div>'
                    f'<div class="gw-q sm">{theme.esc(e["title"])}</div>',
                    theme.status_chip(e["status"]),
                )
                st.html(theme.bullets([(b["text"], b.get("source_label") or "") for b in e["bullets"]]))
                if e["links"]:
                    st.html(theme.link_list(e["links"]))
                st.html(
                    f'<div class="gw-meta" style="display:flex;align-items:center;gap:6px">{theme.icon("sync_alt", size=16)}'
                    f"Reused in {e['times_reused']} support {'answer' if e['times_reused'] == 1 else 'answers'}</div>"
                )
                c1, c2 = st.columns(2) if e.get("recent_usages") else (st.container(), st.container())
                if e.get("recent_usages"):
                    with c1, st.expander(f"Recent Reuse ({len(e['recent_usages'])})"):
                        for u in e["recent_usages"]:
                            st.markdown(f"- “{u['question_text']}” · similarity {u['similarity']:.2f}")
                with c2 if e.get("recent_usages") else c1, st.expander("Inspect Sources"):
                    try:
                        found = core.get("/claims", explainer_id=e["id"])
                        if not found:
                            st.caption("No source details were recorded for this explainer.")
                        for c in found:
                            st.markdown(f"**{c['text']}**")
                            if c.get("source_url"):
                                st.markdown(
                                    f"[{c.get('source_title') or c['source_url']}]({c['source_url']}) · last updated {c.get('as_of') or 'n/a'}"
                                )
                    except ApiError as err:
                        st.warning(str(err))
                if e.get("retired_reason"):
                    st.html(f'<div class="gw-meta">Retired: {theme.esc(e["retired_reason"])}</div>')
                if e["status"] == "published" and approver:
                    with st.container(key=f"foot_e{e['id']}"):
                        with st.form(f"retire_{e['id']}", border=False):
                            r1, r2 = st.columns([4, 1.4], vertical_alignment="center")
                            why = r1.text_input(
                                "Reason for retiring",
                                key=f"why_{e['id']}",
                                placeholder="Reason for retiring this explainer (required)",
                                label_visibility="collapsed",
                            )
                            if r2.form_submit_button("Confirm retire", width="stretch"):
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
