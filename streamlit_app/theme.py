"""Design system helpers for the Streamlit app: warm paper neutrals, ink text and one deep pine accent, hairline cards,
tabular numerals, a Light (default) and a Dark theme, built from our own markup instead of Streamlit's defaults.

Colours, spacing and widget overrides live in `assets/gw.css` (tokens per theme); the theme switch is `assets/gw.js`.
Python only emits markup with `gw-*` classes. Every dynamic string goes through `esc()` before it reaches the page.
"""

from __future__ import annotations

import hashlib
import html
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import streamlit as st

from streamlit_app import labels

ASSETS = Path(__file__).with_name("assets")
SOURCE_HASH = hashlib.sha1(Path(__file__).read_bytes()).hexdigest()  # noqa: S324 - lets hotreload.refresh() see a stale import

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


def route_chip(route: str, code: str | None = None) -> str:
    out = chip(labels.route(route), labels.ROUTE_TONE.get(route, "neutral"))
    if route == "CANONICAL_REUSE" and code:
        out += chip(code, "neutral", mono=True)
    return out


def status_chip(status: str, label: str | None = None) -> str:
    return chip(label or labels.status(status), labels.status_tone(status), dot=True)


def flag_chip(f: dict[str, Any]) -> str:
    """A reviewer flag as a sentence ("User asked for advice"), never its code."""
    return chip(
        labels.flag(f.get("code"), f.get("message")), "err" if f.get("layer") in ("validator", "guard") else "warn"
    )


def kv(rows: list[tuple[str, str]]) -> None:
    """Label/value details. Values are plain text and are escaped here."""
    st.html('<dl class="gw-kv">' + "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in rows) + "</dl>")


def checks(items: list[dict[str, Any]]) -> None:
    st.html(
        '<div class="gw-checks">'
        + "".join(
            f'<div><span class="{"ok" if v["passed"] else "no"}">{icon("check_circle" if v["passed"] else "cancel", fill=True, size=16)}</span> '
            f"<b>{esc(labels.check(v['name']))}</b>"
            + (f'<span class="dt">{esc(v["detail"])}</span>' if v.get("detail") else "")
            + "</div>"
            for v in items
        )
        + "</div>"
    )


def agent_trace(note: str | None) -> None:
    """The Agent Routing Trace: route, the agents that handled it, why, what was retrieved and the review outcome."""
    rows = labels.trace(note)
    if not rows:
        st.caption("No routing note was recorded.")
        return
    out = []
    for label, kind, text in rows:
        if kind == "route":
            val = chip(labels.route(text), labels.ROUTE_TONE.get(text, "neutral"))
        elif kind == "agents":
            val = (
                '<span class="gw-chain">'
                + '<i class="gw-i">chevron_right</i>'.join(f"<span>{esc(a.strip())}</span>" for a in text.split(">"))
                + "</span>"
            )
        elif kind == "flags":
            val = "".join(chip(t, "warn") for t in text.split(", "))
        else:
            val = esc(text)
        out.append(f"<dt>{esc(label)}</dt><dd>{val}</dd>")
    st.html('<dl class="gw-kv gw-trace">' + "".join(out) + "</dl>")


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
    st.html(f"<style>{_read('gw.css')}</style>")  # style-only html is sent to the event container: it takes no space
    st.html(f"<script>{_read('gw.js')}</script>", unsafe_allow_javascript=True)


def header(title: str, subtitle: str = "", chips: str = "") -> None:
    st.html(
        f'<div class="gw-head"><h1>{esc(title)}{chips}</h1>'
        + (f"<p>{esc(subtitle)}</p>" if subtitle else "")
        + "</div>"
    )


def section(text: str) -> None:
    st.html(f'<div class="gw-sec">{esc(text)}</div>')


def panel_head(title: str, desc: str = "", right: str = "") -> None:
    st.html(
        f'<div class="gw-ph"><div><h3>{esc(title)}</h3>'
        + (f"<p>{esc(desc)}</p>" if desc else "")
        + f"</div>{right}</div>"
    )


def stats(items: list[dict[str, Any]]) -> None:
    """One strip of figures (label, value, hint, tone), not four separate cards."""
    cells = "".join(
        f'<div class="gw-stat {esc(i.get("tone", ""))}"><div class="l"><i></i>{esc(i["label"])}</div>'
        f'<div class="v">{esc(i["value"])}</div><div class="h">{esc(i.get("hint", ""))}</div></div>'
        for i in items
    )
    st.html(f'<div class="gw-stats" style="--n:{len(items)}">{cells}</div>')


def notice(kind: str, text_html: str, ico: str | None = None) -> None:
    """kind: info | ok | warn | err. `text_html` must already be escaped (use esc() on dynamic parts)."""
    ico = ico or {"info": "info", "ok": "check_circle", "warn": "warning", "err": "error"}.get(kind, "info")
    lead = '<span class="gw-spin"></span>' if ico == "spin" else icon(ico, fill=True)
    st.html(f'<div class="gw-notice {kind}" role="status">{lead}<div>{text_html}</div></div>')


def empty(ico: str, title: str, msg: str = "") -> None:
    st.html(
        f'<div class="gw-empty">{icon(ico)}<b>{esc(title)}</b>' + (f"<span>{esc(msg)}</span>" if msg else "") + "</div>"
    )


def toast_from_state() -> None:
    """Messages left by an action just before st.rerun()."""
    if "toast" in st.session_state:
        kind, msg = st.session_state.pop("toast")
        notice({"success": "ok", "warning": "warn", "error": "err"}.get(kind, "info"), esc(msg))


def rank_row(
    rank: int,
    label: str,
    value: int,
    maximum: int,
    top: bool,
    share: int | None = None,
    desc: str = "",
    plain: bool = False,
    unit: str = "",
) -> str:
    """One ranked line: rank, name, count and share on the first line, a thin bar, then the description (two lines at most)."""
    pct = 0 if maximum <= 0 else max(2, round(100 * value / maximum))
    shr = f"<i>{share}%</i>" if share is not None else ""
    d = f'<div class="d">{esc(desc)}</div>' if desc else ""
    return (
        f'<div class="gw-row{" top" if top else ""}{" plain" if plain else ""}"><span class="n">{rank:02d}</span><span class="t">{esc(label)}</span>'
        f'<span class="m"><b>{value}{esc(unit)}</b>{shr}</span><div class="b"><i style="width:{pct}%"></i></div>{d}</div>'
    )


def action_row(kind: str, title: str, where: str, status_html: str, first: bool = False) -> str:
    """One approval action in a list: a small icon tile for the destination, what it does, where it goes and its status."""
    ico = {"google_doc": "description", "gmail_draft": "mail", "gmail_send": "mail"}.get(kind, "publish")
    return (
        f'<div class="gw-act{" first" if first else ""}"><span class="ic">{icon(ico)}</span>'
        f'<div><b>{esc(title)}</b><span class="w">{esc(where)}</span></div>{status_html}</div>'
    )


def bullets(items: list[tuple[str, str]]) -> str:
    """(text, source label) pairs as a quiet bulleted list."""
    return (
        '<ul class="gw-bul">'
        + "".join(
            f"<li>{esc(t)}" + (f'<span class="src">{esc(src)}</span>' if src else "") + "</li>" for t, src in items
        )
        + "</ul>"
    )


def link_list(urls: list[str], label: Any = None) -> str:
    """Outbound links, rendered as short host-style labels; the full URL stays in the href."""
    label = label or (lambda u: u.removeprefix("https://").removeprefix("http://").removeprefix("www.").rstrip("/"))
    return (
        '<div class="gw-links">'
        + "".join(
            f'<a href="{esc(u)}" target="_blank" rel="noopener noreferrer">{icon("open_in_new", size=15)}{esc(label(u))}</a>'
            for u in urls
        )
        + "</div>"
    )


# the weekly loop, grouped into five phases a person can follow
PHASES = ["Read reviews", "Find themes", "Spot confusion", "Draft the pulse", "Check and queue"]
_ORDER = [
    "ingest",
    "cluster",
    "label",
    "rank",
    "confusion",
    "repeated_questions",
    "explainer",
    "pulse",
    "validate",
    "create_actions",
]
_PHASE_END = ["ingest", "rank", "repeated_questions", "pulse", "create_actions"]  # last backend step of each phase


def stepper(last_done: str | None) -> None:
    """Progress of a run in flight. `last_done` is the last finished backend step (None: nothing finished yet)."""
    finished = _ORDER.index(last_done) + 1 if last_done in _ORDER else 0
    done = [finished > _ORDER.index(end) for end in _PHASE_END]
    current = next((i for i, d in enumerate(done) if not d), len(PHASES))
    items = []
    for i, name in enumerate(PHASES):
        state = "done" if done[i] else "now" if i == current else ""
        mark = icon("check", size=14) if state == "done" else ""
        items.append(f'<li class="{state}"><span class="s">{mark}</span>{esc(name)}</li>')
    st.html(f'<ol class="gw-steps" aria-label="Run progress">{"".join(items)}</ol>')


def card_head(left_html: str, right_html: str = "") -> None:
    """Top line of an item card: identity on the left (already escaped), status on the right."""
    st.html(f'<div class="gw-chead"><div class="l">{left_html}</div><div class="r">{right_html}</div></div>')


def run_bar(status_html: str, title: str, sub: str, summary: str = "") -> None:
    """Which run is on screen: status, week, date range and, when there are actions, how far approval has got."""
    tail = f'<span class="sum">{esc(summary)}</span>' if summary else ""
    st.html(
        f'<div class="gw-runbar"><div class="who">{status_html}<span class="ttl">{esc(title)}</span><span class="sub">{esc(sub)}</span></div>{tail}</div>'
    )


def quote(text: str, source: str) -> str:
    return f'<div class="gw-quote"><p class="q">{esc(text)}</p><div class="s">{esc(source)}</div></div>'


def table(headers: list[str], rows: list[list[str]], url_col: int | None = None) -> None:
    """Rows are already-escaped HTML cells."""
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td{' class=u' if i == url_col else ''}>{c}</td>" for i, c in enumerate(r)) + "</tr>"
        for r in rows
    )
    st.html(
        f'<div class="gw-tablewrap"><table class="gw-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'
    )


# ---------------------------------------------------------------- top navigation bar

NAV_SCOPE = ".st-key-topnav"  # the keyed container app.py draws the navigation in; badges and active state are scoped to it


def nav_badges(badges: dict[str, tuple[int, bool]]) -> str:
    """CSS that writes a count after a navigation link. `badges` maps url_path -> (count, warn); "" is the default page,
    whose link has no path. Numbers only, so nothing here needs escaping."""
    out = []
    for path, (n, warn) in badges.items():
        if not isinstance(n, int) or n <= 0:
            continue
        link = 'a[data-testid="stPageLink-NavLink"]'
        pick = (
            [f'{NAV_SCOPE} {link}[href$="{path}"]']
            if path
            else [
                f'{NAV_SCOPE} {link}:not([href])',
                f'{NAV_SCOPE} {link}[href=""]',
                f'{NAV_SCOPE} {link}[href="/"]',
            ]
        )
        colour = "var(--gw-warn-text)" if warn else "var(--gw-text-3)"
        bg = "var(--gw-warn-soft)" if warn else "var(--gw-surface-3)"
        body = (
            f'{{content:"{n}";margin-left:7px;min-width:20px;padding:0 6px;border-radius:999px;font-size:11px;font-weight:600;'
            f"line-height:18px;text-align:center;font-variant-numeric:tabular-nums;color:{colour};background:{bg}}}"
        )
        out.append(",".join(s + "::after" for s in pick) + body)
    return "<style>" + "".join(out) + "</style>" if out else ""


def nav_active(path: str) -> str:
    """CSS that marks the current page's link in the top bar. Streamlit only sets aria-current on sidebar navigation, so the
    current page (`st.navigation(...).url_path`, "" for the default page) is styled from here, like the count badges."""
    if not re.fullmatch(r"[A-Za-z0-9_-]*", path or ""):
        return ""
    link = 'a[data-testid="stPageLink-NavLink"]'
    pick = (
        [f'{NAV_SCOPE} {link}[href$="{path}"]']
        if path
        else [f'{NAV_SCOPE} {link}:not([href])', f'{NAV_SCOPE} {link}[href=""]', f'{NAV_SCOPE} {link}[href="/"]']
    )
    return "<style>" + ",".join(pick) + "{color:var(--gw-text) !important;box-shadow:inset 0 -2px 0 var(--gw-accent)}</style>"


def brand(compact: bool = False) -> None:
    """The product mark. `compact` is the top-bar version: the same mark and name, no padding for a sidebar."""
    st.html(
        f'<div class="gw-brand{" top" if compact else ""}"><span class="gw-mark"></span>'
        "<div><b>GrowwAI</b><span>Support &amp; Feedback Hub</span></div></div>"
    )


def nav_label(text: str) -> None:
    st.html(f'<div class="gw-navlabel">{esc(text)}</div>')


def theme_switch(compact: bool = False) -> None:
    """Light / Dark / System. aria-pressed starts at System (the default); assets/gw.js keeps it in step with the saved choice.
    `compact` (the top bar) shows icons only; the buttons keep their aria-labels, so screen readers still name them."""
    head = "" if compact else '<div class="gw-side-lab">Appearance</div>'
    light, dark, system = ("", "", "") if compact else ("Light", "Dark", "System")
    st.html(
        f'<div>{head}<div class="gw-seg{" compact" if compact else ""}" role="group" aria-label="Theme">'
        f'<button type="button" data-mode="light" aria-pressed="false" aria-label="Light theme" title="Light theme">{icon("light_mode", size=16)}{light}</button>'
        f'<button type="button" data-mode="dark" aria-pressed="false" aria-label="Dark theme" title="Dark theme">{icon("dark_mode", size=16)}{dark}</button>'
        f'<button type="button" data-mode="system" aria-pressed="true" aria-label="Match the system theme" title="Match the system theme">{icon("computer", size=16)}{system}</button></div></div>'
    )


def firewall_status() -> None:
    st.html(
        '<div class="gw-fw" title="Every message is scrubbed of personal data (PAN, Aadhaar, phone, email) before it reaches an LLM">'
        f"{icon('verified_user', fill=True)}<span>PII firewall active</span></div>"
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
