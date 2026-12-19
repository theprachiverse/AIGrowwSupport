"""Approvals: the exact payload of every action, before anything is written to Google Docs, Gmail or the Canonical RAG."""

import streamlit as st
import streamlit.components.v1 as components
from streamlit_app import core, theme
from streamlit_app.core import ApiError

TABS = [
    ("awaiting_approval", "Awaiting approval"),
    ("executed", "Approved & executed"),
    ("needs_verification", "Needs verification"),
    ("rejected", "Rejected"),
]
TITLES = {
    "GDOC_APPEND_PULSE": "Append Weekly Pulse to Google Doc", "GDOC_APPEND_EXPLAINER": "Append Canonical Explainer to Google Doc",
    "GMAIL_DRAFT_PULSE": "Create Gmail Draft for Growth Team", "GMAIL_SEND_PULSE": "Send Pulse Email to Growth Team",
    "PUBLISH_CANONICAL_EXPLAINER": "Publish Canonical Explainer",
}  # fmt: skip
me = core.identity()
approver = me is not None and me.role == "approver"

theme.header(
    "Approvals",
    "Explicit, single-action human sign-off before anything is written to Google Docs, Gmail or the Canonical RAG",
)
if "toast" in st.session_state:
    kind, msg = st.session_state.pop("toast")
    {"success": st.success, "warning": st.warning, "error": st.error}[kind](msg)
if not approver:
    st.info(
        "You have the Support role: you can review every payload, but only an Approver can approve or reject an action."
    )

data = {key: core.get("/actions", status=key) for key, _ in TABS}
tab_objs = st.tabs([f"{label} ({len(data[key])})" for key, label in TABS])


def done(msg: str, kind: str = "success") -> None:
    st.session_state["toast"] = (kind, msg)
    st.rerun()


def card(a: dict, key: str) -> None:
    d, w = a["destination"], a.get("weekly_run")
    with st.container(border=True):
        wk = f" · {w['iso_year']}-W{w['iso_week']:02d}" if w else ""
        st.markdown(
            f'<div class="gw-meta">Action #{a["id"]}{wk}</div><div class="gw-q">{theme.esc(TITLES.get(a["type"], a["type"]))}</div>'
            + theme.chip(
                a["status"].replace("_", " ").title(),
                {
                    "awaiting_approval": "warning",
                    "executed": "primary",
                    "failed": "error",
                    "needs_verification": "warning",
                }.get(a["status"], "neutral"),
            ),
            unsafe_allow_html=True,
        )
        where = {"google_doc": "Google Doc", "gmail_draft": "Gmail draft", "gmail_send": "Gmail send"}.get(
            d.get("kind"), "Canonical RAG (internal)"
        )
        lines = [f"**Where:** {where}"]
        if d.get("kind") == "google_doc":
            lines.append(
                "**Document:** "
                + (
                    "a new document is created on approval"
                    if d.get("new_doc")
                    else (d.get("doc_title") or "the configured pulse document")
                )
            )
            if d.get("heading"):
                lines.append(f"**Section heading:** {d['heading']}")
        if d.get("to"):
            to = d["to"] if isinstance(d["to"], str) else ", ".join(d["to"])
            lines.append(f"**To:** {to}")
        if d.get("subject"):
            lines.append(f"**Subject:** {d['subject']}")
        st.markdown("  \n".join(lines))
        theme.section("Exact payload preview")
        st.code(a["payload_preview"], language=None, wrap_lines=True)
        if a.get("payload_html"):
            with st.expander("Email as sent (rendered)"):
                components.html(a["payload_html"], height=420, scrolling=True)
        if a.get("validators"):
            theme.section("Checks")
            st.markdown(
                "<br>".join(
                    f"<span class='{'gw-pass' if v['passed'] else 'gw-fail'}'>{'✔' if v['passed'] else '✖'}</span> <b>{theme.esc(v['name'])}</b> <span class='gw-meta'>{theme.esc(v['detail'])}</span>"
                    for v in a["validators"]
                ),
                unsafe_allow_html=True,
            )
        st.markdown(
            f"<span class='gw-meta'>payload hash</span> <span class='gw-mono'>{theme.esc(a['payload_hash'][:16])}…</span>"
            + (
                f" &nbsp; <span class='gw-meta'>approved by {theme.esc(a['approved_by'])}</span>"
                if a.get("approved_by")
                else ""
            ),
            unsafe_allow_html=True,
        )
        if a.get("error"):
            st.error(a["error"])
        if a.get("external_url"):
            st.markdown(f"[Open result]({a['external_url']})")
        s = a.get("send")
        if a["status"] == "awaiting_approval" and approver:
            c1, c2 = st.columns(2)
            if c1.button("Approve & Execute This Action", key=f"ok_{key}_{a['id']}", type="primary", width="stretch"):
                try:
                    core.post(f"/actions/{a['id']}/approve", {"payload_hash": a["payload_hash"]})
                    done(f"Action #{a['id']} approved: the worker is executing it.")
                except ApiError as e:
                    if e.status == 409:
                        done("Content changed; review again. Reloaded latest payload from server.", "warning")
                    st.error(f"Approval failed: {e}")
            if c2.button("Reject", key=f"no_{key}_{a['id']}", width="stretch"):
                try:
                    core.post(f"/actions/{a['id']}/reject")
                    done(f"Action #{a['id']} rejected.")
                except ApiError as e:
                    st.error(f"Rejection failed: {e}")
        if a["status"] == "needs_verification" and approver:
            st.caption("The write may or may not have happened. Check the destination, then record the outcome.")
            c1, c2 = st.columns(2)
            for col, outcome, label in (
                (c1, "executed", "It was written"),
                (c2, "not_executed", "Not found, retry approval"),
            ):
                if col.button(label, key=f"v_{outcome}_{key}_{a['id']}", width="stretch"):
                    try:
                        core.post(f"/actions/{a['id']}/mark-verified", {"outcome": outcome})
                        done("Outcome recorded.")
                    except ApiError as e:
                        st.error(f"Verification failed: {e}")
        if a["status"] == "executed" and s and s.get("enabled") and approver:
            if s.get("can_send"):
                if st.button("Send Pulse Email to Growth Team", key=f"send_{key}_{a['id']}"):
                    try:
                        core.post(f"/actions/{a['id']}/send", {"payload_hash": a["payload_hash"]})
                        done("Send queued.")
                    except ApiError as e:
                        st.error(f"Send failed: {e}")
            elif s.get("status"):
                st.caption(f"Send status: {s['status']}")


for (key, _label), tab in zip(TABS, tab_objs, strict=True):
    with tab:
        if not data[key]:
            st.info(
                {
                    "awaiting_approval": "Nothing is waiting on you. Actions generated by the Weekly Product Pulse loop appear here for individual, hash-bound sign-off.",
                    "executed": "No approved action has been executed yet.",
                    "needs_verification": "No action is waiting for its outcome to be confirmed.",
                    "rejected": "No action has been rejected.",
                }[key]
            )
        for a in data[key]:
            card(a, key)
