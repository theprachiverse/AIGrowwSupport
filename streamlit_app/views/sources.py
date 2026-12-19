"""Sources: every page the system may cite, with its last-checked date."""

from datetime import date, datetime

import pandas as pd
import streamlit as st
from streamlit_app import core, theme

theme.header("Sources", "Exactly where every factual claim can come from, and when each page was last checked")
rows = core.get("/sources")


def age_days(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        return (date.today() - datetime.fromisoformat(iso[:10]).date()).days
    except ValueError:
        return None


stale = [r for r in rows if (age_days(r.get("last_checked_at")) or 0) > 35 or not r.get("last_checked_at")]
k = st.columns(3)
theme.kpi(k[0], "Citable sources", len(rows), "📚", "primary")
theme.kpi(k[1], "Publishers", len({r["publisher"] for r in rows}), "🏛️")
theme.kpi(k[2], "Not checked in 35 days", len(stale), "⏰", "warning" if stale else "secondary")
st.write("")

f1, f2, f3 = st.columns([1.2, 1.2, 2])
pub = f1.selectbox(
    "Publisher", ["All publishers"] + sorted({r["publisher"] for r in rows}), label_visibility="collapsed"
)
kind = f2.selectbox(
    "Kind",
    ["All Kinds", "corpus", "educational"],
    format_func=lambda x: {"corpus": "Corpus", "educational": "Educational"}.get(x, x),
    label_visibility="collapsed",
)
q = f3.text_input("Search", placeholder="Search sources...", label_visibility="collapsed").lower()

view = [
    r
    for r in rows
    if (pub.startswith("All") or r["publisher"] == pub)
    and (kind.startswith("All") or r["kind"] == kind)
    and (not q or q in (r["title"] + " " + r["url"]).lower())
]
if not view:
    st.info("No sources match the filters.")
else:
    df = pd.DataFrame([{"Title": r["title"], "Publisher": r["publisher"], "Kind": r["kind"], "Volatility": r["volatility"],
                        "Last checked": (r.get("last_checked_at") or "")[:10] or "never", "URL": r["url"]} for r in view])  # fmt: skip
    st.dataframe(
        df,
        hide_index=True,
        width="stretch",
        column_config={"URL": st.column_config.LinkColumn("URL", display_text="open")},
    )
st.caption("Only these pages can be cited. Anything else is refused before it reaches a reply.")
