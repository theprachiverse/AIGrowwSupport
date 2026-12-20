"""GrowwAI Support & Feedback Hub: Streamlit entry point.  Run:  streamlit run streamlit_app/app.py

Community Cloud: main file `streamlit_app/app.py`, Python 3.12, secrets as in streamlit_app/secrets.example.toml.
The navigation is registered with Streamlit (so client-side page switches keep the session) but drawn by us (`position="hidden"`
plus `st.page_link`) in a sticky top bar: the brand and the pages with their count badges on the left, the PII-firewall status,
the Light/Dark switch and an account menu (user, model usage, demo data, sign out) on the right. There is no sidebar, so there
is no open/close control to get wrong in either theme.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

import streamlit as st  # noqa: E402

st.set_page_config(
    page_title="GrowwAI Support & Feedback Hub", page_icon=":material/hub:", layout="wide", initial_sidebar_state="collapsed"
)

from streamlit_app import freshness  # noqa: E402

freshness.ensure_current()  # a new deploy can leave the old backend in memory: restart it before anything below imports it

from streamlit_app import hotreload  # noqa: E402

hotreload.refresh()  # a redeploy can leave an old `theme` in memory under new pages

from streamlit_app import core, theme  # noqa: E402

core.boot()
me = core.gate()
theme.inject()

try:
    counts = core.get("/metrics")
    pending_queue = (
        counts["drafts"].get("ready", 0) + counts["drafts"].get("flagged", 0) + counts["jobs"].get("queued", 0)
    )
    awaiting = counts["actions"].get("awaiting_approval", 0)
    usage = counts.get("llm_usage") or {}
except Exception:  # noqa: BLE001 - counts are decoration; a failure must not block the workspace
    pending_queue = awaiting = 0
    usage = {}

V = "views/"
pulse = st.Page(V + "pulse.py", title="Weekly Pulse", icon=":material/monitoring:", url_path="pulse")
approvals = st.Page(V + "approvals.py", title="Approvals", icon=":material/task_alt:", url_path="approvals")
queue = st.Page(V + "queue.py", title="Support Queue", icon=":material/inbox:", url_path="queue", default=True)
explainers = st.Page(
    V + "explainers.py", title="Canonical Explainers", icon=":material/auto_stories:", url_path="explainers"
)
sources = st.Page(V + "sources.py", title="Sources", icon=":material/folder_check:", url_path="sources")
nav = st.navigation([pulse, approvals, queue, explainers, sources], position="hidden")

if nav_css := theme.nav_active(nav.url_path) + theme.nav_badges({"approvals": (awaiting, True), "": (pending_queue, False)}):
    st.html(nav_css)  # current-page marker and count badges; st.html("") raises, hence the guard

first_name = (me.name or "User").split()[0]
with st.container(key="topnav", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", gap="medium"):
    with st.container(key="topnav_l", horizontal=True, vertical_alignment="center", gap="small"):
        theme.brand(compact=True)
        st.page_link(pulse, label="Weekly Pulse")
        st.page_link(approvals, label="Approvals")
        st.page_link(queue, label="Support Queue")
        st.page_link(explainers, label="Explainers")
        st.page_link(sources, label="Sources")
    with st.container(key="topnav_r", horizontal=True, vertical_alignment="center", gap="small"):
        theme.firewall_status()
        theme.theme_switch(compact=True)
        with st.popover(first_name, icon=":material/account_circle:"):
            with st.container(width=300, key="acct"):
                theme.user_chip(me.name, me.role)
                if usage and (usage.get("weekly_runs") or usage.get("questions", {}).get("count")):
                    with st.expander("Model usage (free-tier budget)"):
                        qu = usage["questions"]
                        if qu["count"]:
                            st.caption(
                                f"Questions: {qu['count']} answered · {qu['calls']} calls · {qu['tokens_in']:,} in / {qu['tokens_out']:,} out tokens "
                                f"(about {(qu['tokens_in'] + qu['tokens_out']) // qu['count']:,} per question)"
                            )
                        for w in usage["weekly_runs"]:
                            st.caption(
                                f"Week {w['iso_week']} {w['iso_year']}: {w['calls']} calls · {w['tokens_in']:,} in / {w['tokens_out']:,} out tokens"
                            )
                if me.role == "approver":
                    with st.expander("Demo data"):
                        st.caption("Removes every question, draft, review, pulse, explainer and approval. Sources and the search index stay.")
                        word = st.text_input("Type CLEAR to confirm", key="clear_word", label_visibility="collapsed", placeholder="Type CLEAR")
                        if st.button("Clear demo data", key="clear_btn", width="stretch"):
                            try:
                                r = core.post("/admin/clear-demo-data", {"confirm": word})
                                st.session_state["toast"] = ("success", f"Cleared {sum(r['removed'].values()):,} rows.")
                                st.session_state.pop("clear_word", None)
                                st.rerun()
                            except core.ApiError as e:
                                st.error(str(e))
                st.button("Sign out", on_click=core.sign_out, width="stretch", icon=":material/logout:", type="tertiary")

nav.run()
