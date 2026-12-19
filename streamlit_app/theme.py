"""Design system helpers for the Streamlit app: the same product identity as the Next.js app (navy + cyan, hairline panels,
tabular numerals, Light/Dark switch), built from our own markup instead of Streamlit's defaults.

Colours, spacing and widget overrides live in `assets/gw.css` (tokens per theme); the theme switch is `assets/gw.js`.
Python only emits markup with `gw-*` classes. Every dynamic string goes through `esc()` before it reaches the page.
"""

from __future__ import annotations

import html
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import streamlit as st

ASSETS = Path(__file__).with_name("assets")

# ---------------------------------------------------------------- escaping, icons, small pieces


def esc(v: Any) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def icon(name: str, fill: bool = False, size: int | None = None) -> str:
    style = f' style="font-size:{size}px"' if size else ""
    return f'<span class="gw-i{" fill" if fill else ""}" aria-hidden="true"{style}>{esc(name)}</span>'




def chip(text: str, tone: str = "neutral", mono: bool = False, dot: bool = False) -> str:
    """tone: accent | ok | warn | err | info | neutral"""
    d = '<span class="d"></span>' if dot else ""
    return f'<span class="gw-chip {tone}{" mono" if mono else ""}">{d}{esc(text)}</span>'


ROUTE_LABEL = {
    "FACTUAL_LOOKUP": ("Factual Lookup", "accent"), "CANONICAL_REUSE": ("Canonical Reuse", "info"),
    "REFUSE_ADVICE": ("Refuse Advice", "neutral"), "REFUSE_ACCOUNT": ("Refuse Account", "neutral"),
    "OUT_OF_DOMAIN": ("Out Of Domain", "neutral"), "APP_TROUBLE": ("App Trouble", "neutral"),
    "FALLBACK_NOT_COVERED": ("Fallback Not Covered", "neutral"),
}  # fmt: skip

STATUS_TONE = {
    "ready": "ok", "approved": "ok", "executed": "ok", "published": "ok", "completed": "ok", "validated": "ok",
    "flagged": "err", "failed": "err", "needs_attention": "err",
    "queued": "warn", "awaiting_approval": "warn", "needs_verification": "warn", "pending_approval": "warn",
    "running": "accent", "rejected": "neutral", "retired": "neutral", "draft": "neutral",
}  # fmt: skip


def route_chip(route: str, code: str | None = None) -> str:
    label, tone = ROUTE_LABEL.get(route, (str(route).replace("_", " ").title(), "neutral"))
    out = chip(label, tone)
    if route == "CANONICAL_REUSE" and code:
        out += chip(code, "neutral", mono=True)
    return out


def status_chip(status: str, label: str | None = None) -> str:
    return chip(label or status.replace("_", " ").title(), STATUS_TONE.get(status, "neutral"), dot=True)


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


def ago(iso: str | None) -> str:
    """'10 mins ago' style, as the Next.js queue shows it."""
    if not iso:
        return ""
    try:
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=UTC)
    except ValueError:
        return iso
    s = max(0, int((datetime.now(UTC) - d).total_seconds()))
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{s // 60} min{'s' if s // 60 != 1 else ''} ago"
    if s < 86400:
        return f"{s // 3600} hr{'s' if s // 3600 != 1 else ''} ago"
    if s < 7 * 86400:
        return f"{s // 86400} day{'s' if s // 86400 != 1 else ''} ago"
    return fmt_dt(iso)


def week_period(year: int, week: int) -> str:
    """'30 Nov - 06 Dec 2026' for an ISO week (Monday to Sunday)."""
    try:
        a = date.fromisocalendar(year, week, 1)
        b = date.fromisocalendar(year, week, 7)
    except ValueError:
        return f"{year}-W{week:02d}"
    return f"{a.strftime('%d %b')} – {b.strftime('%d %b %Y')}"


# ---------------------------------------------------------------- page-level blocks


def _read(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def inject() -> None:
    """Stylesheet + theme switch. Safe to call on every run; the markup is identical so Streamlit does not re-mount it."""
    st.html(f'<style>{_read("gw.css")}</style>')  # style-only html is sent to the event container: it takes no space
    st.html(f"<script>{_read('gw.js')}</script>", unsafe_allow_javascript=True)


def header(title: str, subtitle: str = "", chips: str = "") -> None:
    st.html(
        f'<div class="gw-head"><h1>{esc(title)}{chips}</h1>' + (f"<p>{esc(subtitle)}</p>" if subtitle else "") + "</div>"
    )


def section(text: str) -> None:
    st.html(f'<div class="gw-sec">{esc(text)}</div>')


def panel_head(title: str, desc: str = "", right: str = "") -> None:
    st.html(
        f'<div class="gw-ph"><div><h3>{esc(title)}</h3>' + (f"<p>{esc(desc)}</p>" if desc else "") + f"</div>{right}</div>"
    )


def stats(items: list[dict[str, Any]]) -> None:
    """One strip of figures (label, value, hint, tone), not four separate cards."""
    cells = "".join(
        f'<div class="gw-stat {esc(i.get("tone", ""))}"><div class="l">{esc(i["label"])}</div>'
        f'<div class="v">{esc(i["value"])}</div><div class="h">{esc(i.get("hint", ""))}</div></div>'
        for i in items
    )
    st.html(f'<div class="gw-stats" style="--n:{len(items)}">{cells}</div>')


def notice(kind: str, text_html: str, ico: str | None = None) -> None:
    """kind: info | ok | warn | err. `text_html` must already be escaped (use esc() on dynamic parts)."""
    ico = ico or {"info": "info", "ok": "check_circle", "warn": "warning", "err": "error"}.get(kind, "info")
    st.html(f'<div class="gw-notice {kind}" role="status">{icon(ico, fill=True)}<div>{text_html}</div></div>')


def empty(ico: str, title: str, msg: str = "") -> None:
    st.html(f'<div class="gw-empty">{icon(ico)}<b>{esc(title)}</b>' + (f"<span>{esc(msg)}</span>" if msg else "") + "</div>")


def toast_from_state() -> None:
    """Messages left by an action just before st.rerun()."""
    if "toast" in st.session_state:
        kind, msg = st.session_state.pop("toast")
        notice({"success": "ok", "warning": "warn", "error": "err"}.get(kind, "info"), esc(msg))


def rank_row(rank: int, label: str, value: int, maximum: int, top: bool, share: int | None = None, desc: str = "") -> str:
    pct = 0 if maximum <= 0 else max(2, round(100 * value / maximum))
    shr = f"<i>{share}%</i>" if share is not None else ""
    d = f'<div class="d">{esc(desc)}</div>' if desc else ""
    return (
        f'<div class="gw-row{" top" if top else ""}"><span class="n">{rank:02d}</span><span class="t">{esc(label)}</span>'
        f'<span class="m">{value}{shr}</span><div class="b"><i style="width:{pct}%"></i></div>{d}</div>'
    )


def quote(text: str, source: str) -> str:
    return f'<div class="gw-quote"><p class="q">{esc(text)}</p><div class="s">{esc(source)}</div></div>'


def table(headers: list[str], rows: list[list[str]], url_col: int | None = None) -> None:
    """Rows are already-escaped HTML cells."""
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f'<td{" class=u" if i == url_col else ""}>{c}</td>' for i, c in enumerate(r)) + "</tr>" for r in rows
    )
    st.html(f'<div class="gw-tablewrap"><table class="gw-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')


# ---------------------------------------------------------------- sidebar


def nav_badges(badges: dict[str, tuple[int, bool]]) -> str:
    """CSS that writes a count after a navigation link. `badges` maps url_path -> (count, warn); "" is the default page,
    whose link has no path. Numbers only, so nothing here needs escaping."""
    out = []
    for path, (n, warn) in badges.items():
        if not isinstance(n, int) or n <= 0:
            continue
        link = 'a[data-testid="stPageLink-NavLink"]'
        pick = [f'[data-testid="stSidebar"] {link}[href$="{path}"]'] if path else [f'[data-testid="stSidebar"] {link}:not([href])', f'[data-testid="stSidebar"] {link}[href=""]', f'[data-testid="stSidebar"] {link}[href="/"]']
        colour = "var(--gw-warn-text)" if warn else "var(--gw-text-3)"
        bg = "var(--gw-warn-soft)" if warn else "transparent"
        body = (
            f'{{content:"{n}";margin-left:auto;min-width:20px;padding:0 6px;border-radius:999px;font-size:11px;font-weight:600;'
            f"line-height:18px;text-align:center;font-variant-numeric:tabular-nums;color:{colour};background:{bg}}}"
        )
        out.append(",".join(s + "::after" for s in pick) + body)
    return "<style>" + "".join(out) + "</style>" if out else ""


def brand() -> None:
    st.html(
        f'<div class="gw-brand"><span class="gw-mark"></span><div><b>GrowwAI</b><span>Support &amp; Feedback Hub</span></div></div>'
    )


def nav_label(text: str) -> None:
    st.html(f'<div class="gw-navlabel">{esc(text)}</div>')


def theme_switch() -> None:
    st.html(
        '<div class="gw-seg" role="group" aria-label="Theme">'
        f'<button type="button" data-mode="light" aria-label="Light theme">{icon("light_mode", size=16)}Light</button>'
        f'<button type="button" data-mode="dark" aria-label="Dark theme">{icon("dark_mode", size=16)}Dark</button></div>'
        "<style>html:not([data-gw='light']) .gw-seg button[data-mode='dark'],html[data-gw='light'] .gw-seg button[data-mode='light']"
        "{background:var(--gw-surface);color:var(--gw-text);box-shadow:0 0 0 1px var(--gw-border-strong)}</style>"
    )


def firewall_status() -> None:
    st.html(
        '<div class="gw-fw" title="Every message is scrubbed of personal data (PAN, Aadhaar, phone, email) before it reaches an LLM">'
        '<span class="gw-dot"></span><span>PII firewall: active</span></div>'
    )


def user_chip(name: str, role: str) -> None:
    first = (name or "User").split()[0]
    st.html(
        f'<div class="gw-me"><div class="gw-av">{esc(first[:1].upper())}</div>'
        f'<div><b>Hi, {esc(first)}</b><span class="r">{"Approver" if role == "approver" else "Support"}</span></div></div>'
    )


def email_frame(doc: str, height: int = 420) -> None:
    """The email exactly as the recipient will see it. It is our own generated markup (LLM text is escaped when it is built),
    shown in an iframe so its styles cannot leak into the app. `components.html` is deprecated in newer Streamlit, so fall back to `st.iframe`."""
    try:
        import streamlit.components.v1 as components

        components.html(doc, height=height, scrolling=True)
    except Exception:  # noqa: BLE001 - removed in a newer Streamlit
        st.iframe(doc, height=height)
