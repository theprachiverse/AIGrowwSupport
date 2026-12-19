"""GrowwAI Support & Feedback Hub: Streamlit entry point.  Run:  streamlit run streamlit_app/app.py

Community Cloud: main file `streamlit_app/app.py`, Python 3.12, secrets as in streamlit_app/secrets.example.toml.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

import streamlit as st  # noqa: E402

st.set_page_config(page_title="GrowwAI Support & Feedback Hub", page_icon=":material/hub:", layout="wide")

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
except Exception:  # noqa: BLE001 - counts are decoration; a failure must not block the workspace
    pending_queue = awaiting = 0

V = "views/"
pages = {
    "Product Pulse": [
        st.Page(V + "pulse.py", title="Weekly Pulse", icon=":material/monitoring:", url_path="pulse"),
        st.Page(
            V + "approvals.py",
            title=f"Approvals ({awaiting})" if awaiting else "Approvals",
            icon=":material/task_alt:",
            url_path="approvals",
        ),
    ],
    "Support": [
        st.Page(
            V + "queue.py",
            title=f"Support Queue ({pending_queue})" if pending_queue else "Support Queue",
            icon=":material/inbox:",
            url_path="queue",
            default=True,
        ),
        st.Page(
            V + "explainers.py", title="Canonical Explainers", icon=":material/auto_stories:", url_path="explainers"
        ),
        st.Page(V + "sources.py", title="Sources", icon=":material/folder_check:", url_path="sources"),
    ],
}
theme.brand()
nav = st.navigation(pages)
with st.sidebar:
    st.markdown("---")
    st.markdown(
        f'<div style="font-size:13px;font-weight:600">Hi, {theme.esc(me.name.split()[0] if me.name else "User")}</div>'
        f'<div class="gw-meta">{theme.chip("Approver" if me.role == "approver" else "Support", "primary" if me.role == "approver" else "neutral")}</div>',
        unsafe_allow_html=True,
    )
    st.button("Sign out", on_click=core.sign_out, width="stretch")
nav.run()
