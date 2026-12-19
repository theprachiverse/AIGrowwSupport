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
                st.html(
                    f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px"><div>'
                    f'<div class="gw-q" style="margin-bottom:6px">{theme.esc(e["title"])}</div>'
                    + (theme.chip(e["code"], "info", mono=True) if e.get("code") else "")
                    + theme.chip(f"reused {e['times_reused']}×", "neutral")
                    + (
                        f'<span class="gw-meta">published {theme.esc(theme.fmt_dt(e["published_at"]))}</span>'
                        if e.get("published_at")
                        else ""
                    )
                    + f'</div><div style="flex:none">{theme.status_chip(e["status"])}</div></div>'
                )
                st.html(
                    '<ul style="margin:0;padding-left:1.1rem">'
                    + "".join(f'<li style="margin-bottom:5px">{theme.esc(b["text"])}</li>' for b in e["bullets"])
                    + "</ul>"
                )
                if e["links"]:
                    st.html(
                        '<div style="display:flex;flex-wrap:wrap;gap:4px 16px">'
                        + "".join(
                            f'<a href="{theme.esc(u)}" target="_blank" rel="noopener noreferrer" class="gw-mono" style="font-size:12px">{theme.icon("open_in_new", size=14)} {theme.esc(u)}</a>'
                            for u in e["links"]
                        )
                        + "</div>"
                    )
                c1, c2 = st.columns(2) if e.get("recent_usages") else (st.container(), st.container())
                if e.get("recent_usages"):
                    with c1, st.expander(f"Recent reuse ({len(e['recent_usages'])})"):
                        for u in e["recent_usages"]:
                            st.markdown(f"- “{u['question_text']}” · similarity {u['similarity']:.2f}")
                with (c2 if e.get("recent_usages") else c1), st.expander("Inspect sources"):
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
                        r1, r2 = st.columns([4, 1.2], vertical_alignment="bottom")
                        why = r1.text_input(
                            "Reason for retiring",
                            key=f"why_{e['id']}",
                            placeholder="Reason for retiring (required)",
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
                if e.get("retired_reason"):
                    st.caption(f"Retired: {e['retired_reason']}")
