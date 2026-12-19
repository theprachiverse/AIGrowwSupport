"""Look and feel: the same palette, type scale and components as the Next.js app (frontend/tailwind.config.ts).

Streamlit cannot wrap widgets in arbitrary HTML, so cards are `st.container(border=True)` restyled below, and
badges/chips/stat tiles are small HTML snippets. Every dynamic string goes through `esc()` first.
"""

from __future__ import annotations

import html
from datetime import UTC, datetime
from typing import Any

import streamlit as st

P = {  # light polarity from tailwind.config.ts
    "primary": "#047857", "on_primary": "#FFFFFF", "primary_container": "#E7F4EE", "on_primary_container": "#065F46",
    "secondary": "#57534E", "secondary_container": "#EFEDE8", "on_secondary_container": "#36332F",
    "surface": "#F7F6F2", "container": "#FFFFFF", "container_low": "#F3F1EC",
    "on_surface": "#1C1B19", "variant": "#5C5953", "outline": "#E6E3DC",
    "warning": "#B45309", "warning_container": "#FBF0D9", "on_warning_container": "#6B3A07",
    "error": "#B91C1C", "error_container": "#FCEBE8", "on_error_container": "#8E1B16",
}  # fmt: skip

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;650&family=JetBrains+Mono:wght@500&display=swap');
.stApp, .stApp p, .stApp label, .stApp input, .stApp textarea, .stApp button, .stApp h1, .stApp h2, .stApp h3 {{ font-family: 'Inter', system-ui, sans-serif; }}
[data-testid="stIconMaterial"], .material-icons, .material-symbols-rounded {{ font-family: 'Material Symbols Rounded' !important; }}
.stApp {{ background: {P["surface"]}; color: {P["on_surface"]}; }}
header[data-testid="stHeader"] {{ background: transparent; }}
.block-container {{ padding-top: 2.2rem; max-width: 1180px; }}
h1, h2, h3 {{ letter-spacing: -0.02em; }}
section[data-testid="stSidebar"] {{ background: {P["container"]}; border-right: 1px solid {P["outline"]}; }}
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"] {{ border-radius: 8px; font-size: 13px; font-weight: 550; }}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {{ padding-top: 0; }}
section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] [data-testid="stMarkdownContainer"] {{ margin-top: 0; }}
section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"][aria-current="page"] {{
  background: {P["primary_container"]}; color: {P["on_primary_container"]}; }}
div[data-testid="stVerticalBlockBorderWrapper"] {{ border-radius: 12px; }}
div[data-testid="stVerticalBlockBorderWrapper"]:has(> div > div > div[data-testid="stVerticalBlock"]) {{ border-color: {P["outline"]}; }}
div[data-testid="stContainer"] {{ border-radius: 12px; }}
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
  border-radius: 10px; font-weight: 550; font-size: 13px; border: 1px solid {P["outline"]}; background: {P["container"]}; }}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primaryFormSubmit"] {{
  background: {P["primary"]}; color: {P["on_primary"]}; border-color: {P["primary"]}; }}
.stTextInput input, .stTextArea textarea, .stSelectbox div[data-baseweb="select"] > div {{
  border-radius: 10px; border-color: {P["outline"]}; background: {P["container"]}; font-size: 13px; }}
.gw-title {{ font-size: 22px; line-height: 28px; font-weight: 650; letter-spacing: -0.022em; margin: 0; }}
.gw-sub {{ font-size: 13px; color: {P["variant"]}; margin: 2px 0 14px 0; }}
.gw-label {{ font-size: 11px; letter-spacing: .02em; font-weight: 550; color: {P["variant"]}; text-transform: uppercase; }}
.gw-kpi {{ min-height: 96px; border: 1px solid {P["outline"]}; border-radius: 12px; background: {P["surface"]}; padding: 14px 16px;
  display: flex; justify-content: space-between; align-items: center; box-shadow: 0 1px 2px rgb(28 25 23 / .04); }}
.gw-kpi .v {{ font-size: 26px; font-weight: 650; letter-spacing: -0.02em; font-variant-numeric: tabular-nums; }}
.gw-kpi .h {{ font-size: 12px; color: {P["variant"]}; }}
.gw-ico {{ width: 34px; height: 34px; border-radius: 9px; display:flex; align-items:center; justify-content:center; font-size: 16px; }}
.gw-chip {{ display:inline-flex; align-items:center; gap:5px; padding: 3px 10px; border-radius: 999px; font-family:'JetBrains Mono',monospace;
  font-size: 11px; font-weight: 500; margin: 0 6px 4px 0; border: 1px solid transparent; }}
.gw-primary {{ background: {P["primary_container"]}; color: {P["on_primary_container"]}; }}
.gw-secondary {{ background: {P["secondary_container"]}; color: {P["on_secondary_container"]}; }}
.gw-neutral {{ background: {P["container_low"]}; color: {P["variant"]}; border-color: {P["outline"]}; }}
.gw-warning {{ background: {P["warning_container"]}; color: {P["on_warning_container"]}; }}
.gw-error {{ background: {P["error_container"]}; color: {P["on_error_container"]}; }}
.gw-q {{ font-size: 15px; font-weight: 600; letter-spacing: -0.01em; margin: 2px 0 6px 0; }}
.gw-meta {{ font-size: 12px; color: {P["variant"]}; }}
.gw-draft {{ border-left: 3px solid {P["primary"]}; background: {P["container_low"]}; border-radius: 8px; padding: 10px 14px;
  font-size: 14px; line-height: 22px; margin: 8px 0; }}
.gw-foot {{ font-size: 12px; color: {P["variant"]}; }}
.gw-mono {{ font-family: 'JetBrains Mono', monospace; font-size: 12px; }}
.gw-bar {{ height: 10px; border-radius: 6px; background: {P["container_low"]}; overflow: hidden; }}
.gw-bar > div {{ height: 100%; background: {P["primary"]}; border-radius: 6px; }}
.gw-bar.low > div {{ background: #A8A29E; }}
.gw-quote {{ border-left: 3px solid {P["outline"]}; padding: 2px 12px; margin: 6px 0; font-size: 14px; color: {P["on_surface"]}; }}
.gw-sec {{ font-size: 11px; letter-spacing: .06em; font-weight: 650; text-transform: uppercase; color: {P["variant"]}; margin: 16px 0 6px; }}
.gw-pass {{ color: {P["primary"]}; }} .gw-fail {{ color: {P["error"]}; }}
.gw-gate {{ max-width: 440px; margin: 8vh auto 0; border: 1px solid {P["outline"]}; border-radius: 12px; background: {P["container"]};
  padding: 36px; text-align:center; box-shadow: 0 1px 2px rgb(28 25 23 / .04); }}
.gw-brand {{ width: 28px; height: 28px; border-radius: 8px; background: {P["primary"]}; display:inline-flex; align-items:center; justify-content:center; }}
a {{ color: {P["primary"]}; }}
</style>
"""

BRAND_SVG = (
    '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" '
    'stroke-linejoin="round"><path d="M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6L5.6 18.4"/></svg>'
)


def esc(v: Any) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


LOGO_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="230" height="40" viewBox="0 0 230 40">'
    '<rect x="2" y="6" width="28" height="28" rx="8" fill="#047857"/>'
    '<g transform="translate(9 13) scale(0.58)" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round">'
    '<path d="M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6L5.6 18.4"/></g>'
    '<text x="40" y="18" font-family="Inter, system-ui, sans-serif" font-size="14" font-weight="600" fill="#1C1B19">GrowwAI</text>'
    '<text x="40" y="33" font-family="Inter, system-ui, sans-serif" font-size="11" fill="#5C5953">Support &amp; Feedback Hub</text></svg>'
)


def brand() -> None:
    """The brand block at the top of the sidebar (above the navigation)."""
    st.logo(LOGO_SVG, size="large")


def header(title: str, subtitle: str = "") -> None:
    st.markdown(f'<h1 class="gw-title">{esc(title)}</h1><p class="gw-sub">{esc(subtitle)}</p>', unsafe_allow_html=True)


def chip(text: str, tone: str = "neutral") -> str:
    return f'<span class="gw-chip gw-{tone}">{esc(text)}</span>'


def section(text: str) -> None:
    st.markdown(f'<div class="gw-sec">{esc(text)}</div>', unsafe_allow_html=True)


def kpi(col: Any, label: str, value: Any, icon: str, tone: str = "secondary", hint: str = "") -> None:
    bg = {"secondary": P["secondary_container"], "error": P["error_container"], "primary": P["primary_container"],
          "warning": P["warning_container"]}.get(tone, P["secondary_container"])  # fmt: skip
    col.markdown(
        f'<div class="gw-kpi"><div><div class="gw-label">{esc(label)}</div><div class="v">{esc(value)}</div>'
        f'<div class="h">{esc(hint)}</div></div><div class="gw-ico" style="background:{bg}">{icon}</div></div>',
        unsafe_allow_html=True,
    )


ROUTE_LABEL = {
    "FACTUAL_LOOKUP": ("Factual Lookup", "primary"), "CANONICAL_REUSE": ("Canonical Reuse", "secondary"),
    "REFUSE_ADVICE": ("Refuse Advice", "neutral"), "REFUSE_ACCOUNT": ("Refuse Account", "neutral"),
    "OUT_OF_DOMAIN": ("Out Of Domain", "neutral"), "APP_TROUBLE": ("App Trouble", "neutral"),
    "FALLBACK_NOT_COVERED": ("Fallback Not Covered", "neutral"),
}  # fmt: skip

STATUS_TONE = {
    "ready": "primary",
    "flagged": "error",
    "approved": "primary",
    "rejected": "neutral",
    "queued": "warning",
}


def route_chip(route: str, code: str | None = None) -> str:
    label, tone = ROUTE_LABEL.get(route, (str(route).replace("_", " ").title(), "neutral"))
    if route == "CANONICAL_REUSE" and code:
        label += f" · {code}"
    return chip(label, tone)


def status_chip(status: str) -> str:
    return chip(status.replace("_", " ").title(), STATUS_TONE.get(status, "neutral"))


def fmt_dt(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=UTC)
        return d.astimezone().strftime("%d %b %Y, %H:%M")
    except ValueError:
        return iso


def bar(label: str, value: int, maximum: int, top: bool, note: str = "") -> None:
    pct = 0 if maximum <= 0 else max(2, round(100 * value / maximum))
    st.markdown(
        f'<div style="display:flex;justify-content:space-between;font-size:13px;margin-top:8px"><span><b>{esc(label)}</b> {esc(note)}</span>'
        f'<span class="gw-mono">{value}</span></div><div class="gw-bar {"" if top else "low"}"><div style="width:{pct}%"></div></div>',
        unsafe_allow_html=True,
    )
