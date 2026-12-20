"""Sources: every page the system may cite, with its last-checked date."""

from datetime import date, datetime

import streamlit as st
from streamlit_app import core, labels, theme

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
theme.stats(
    [
        {"label": "Citable sources", "value": len(rows), "hint": "Pages a reply may cite"},
        {"label": "Publishers", "value": len({r["publisher"] for r in rows}), "hint": "AMCs, AMFI, SEBI, Groww"},
        {
            "label": "Not checked in 35 days",
            "value": len(stale),
            "hint": "Candidates for a re-crawl",
            "tone": "warn" if stale else "",
        },
    ]
)

f1, f2, f3 = st.columns([1.2, 1.2, 2])
pub = f1.selectbox(
    "Publisher", ["All publishers"] + sorted({r["publisher"] for r in rows}), label_visibility="collapsed"
)
kind = f2.selectbox(
    "Kind",
    ["All kinds", "corpus", "educational"],
    format_func=lambda x: "All kinds" if x == "All kinds" else labels.source_kind(x),
    label_visibility="collapsed",
)
q = f3.text_input("Search", placeholder="Search sources…", label_visibility="collapsed").lower()

view = [
    r
    for r in rows
    if (pub.startswith("All") or r["publisher"] == pub)
    and (kind.startswith("All") or r["kind"] == kind)
    and (not q or q in (r["title"] + " " + r["url"]).lower())
]
if not view:
    theme.empty("folder_off", "No sources match the filters")
else:
    VOL = {"high": "warn", "medium": "info", "low": "neutral"}
    theme.table(
        ["Title", "Publisher", "Kind", "Volatility", "Last checked", "URL"],
        [
            [
                f"<b>{theme.esc(r['title'])}</b>",
                theme.esc(r["publisher"]),
                theme.chip(labels.source_kind(r["kind"]), "accent" if r["kind"] == "corpus" else "neutral"),
                theme.chip(labels.volatility(r["volatility"]), VOL.get(str(r["volatility"]).lower(), "neutral")),
                f'<span class="gw-mono gw-num">{theme.esc((r.get("last_checked_at") or "")[:10] or "never")}</span>',
                f'<a href="{theme.esc(r["url"])}" target="_blank" rel="noopener noreferrer">{theme.esc(r["url"].removeprefix("https://").removeprefix("http://").removeprefix("www."))}</a>',
            ]
            for r in view
        ],
        url_col=5,
    )
st.caption("Only these pages can be cited. Anything else is refused before it reaches a reply.")
