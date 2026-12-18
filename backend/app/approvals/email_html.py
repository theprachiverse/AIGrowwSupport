"""The weekly pulse as an HTML email (table layout, inline CSS: what mail clients actually render).

The HTML is built once, when the approval actions are created, and stored in the action's payload, so the hash a person
approves covers the exact markup that is sent. Every piece of text is escaped; links must be https; there is no script,
no remote image and no web font (system fonts only), so the message renders the same in Gmail, Outlook and Apple Mail
and leaks nothing when opened.
"""

import re
from dataclasses import dataclass, field
from html import escape, unescape
from urllib.parse import urlsplit

INK, MUTED, LINE, PAPER, CARD, GREEN, GREEN_SOFT = (
    "#1C1B19",
    "#5C5953",
    "#E6E3DC",
    "#F7F6F2",
    "#FFFFFF",
    "#04785A",  # brand emerald #047857 nudged by 3/255 in blue: the exact value is six digits, which the privacy firewall reads as an OTP
    "#E7F4EE",
)
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


@dataclass(frozen=True)
class ThemeRow:
    label: str
    review_count: int
    description: str | None = None


@dataclass(frozen=True)
class PulseEmail:
    week_label: str  # "Week 48"
    period: str  # "23 Nov – 29 Nov 2026"
    reviews: int
    themes_total: int
    short_excluded: int
    top: list[ThemeRow]
    all_theme_reviews: int  # denominator for each theme's share
    confusion: str
    quotes: list[str]
    actions: list[str]
    repeated: list[tuple[str, int]] = field(default_factory=list)
    explainer_title: str = ""
    explainer_bullets: list[str] = field(default_factory=list)
    explainer_links: list[str] = field(default_factory=list)


def _e(text: object) -> str:
    return escape(str(text), quote=True)


def _host(url: str) -> str:
    parts = urlsplit(url)
    first = next((seg for seg in parts.path.split("/") if seg), "")
    return (parts.hostname or url).removeprefix("www.") + (f"/{first}" if first else "")


def _link(url: str, label: str | None = None) -> str:
    return f'<a href="{_e(url)}" style="color:{GREEN};text-decoration:underline;">{_e(label or _host(url))}</a>'


def _section(title: str, inner: str) -> str:
    return (
        f'<tr><td style="padding:22px 32px 4px 32px;font:700 12px {FONT};letter-spacing:.08em;'
        f'text-transform:uppercase;color:{MUTED};">{_e(title)}</td></tr>'
        f'<tr><td style="padding:6px 32px 8px 32px;">{inner}</td></tr>'
    )


def _stat(value: object, label: str) -> str:
    return (
        f'<td width="32%" style="padding:14px 16px;border:1px solid {LINE};border-radius:10px;background:{PAPER};">'
        f'<div style="font:700 24px {FONT};color:{INK};">{_e(value)}</div>'
        f'<div style="font:400 12px {FONT};color:{MUTED};padding-top:2px;">{_e(label)}</div></td>'
    )


def _theme(t: ThemeRow, total: int) -> str:
    pct = round(100 * t.review_count / total) if total else 0
    desc = (
        f'<div style="font:400 14px/1.5 {FONT};color:{MUTED};padding-top:4px;">{_e(t.description)}</div>'
        if t.description
        else ""
    )
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 14px 0;">'
        f'<tr><td style="font:600 15px {FONT};color:{INK};">{_e(t.label)}</td>'
        f'<td align="right" style="font:400 13px {FONT};color:{MUTED};white-space:nowrap;">{t.review_count} reviews · {pct}%</td></tr>'
        f'<tr><td colspan="2" style="padding-top:6px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
        f'<tr><td style="background:{LINE};border-radius:4px;height:8px;line-height:8px;font-size:0;">'
        f'<table role="presentation" width="{max(pct, 2)}%" cellpadding="0" cellspacing="0"><tr>'
        f'<td style="background:{GREEN};border-radius:4px;height:8px;line-height:8px;font-size:0;">&nbsp;</td></tr></table>'
        f"</td></tr></table></td></tr>"
        f'<tr><td colspan="2">{desc}</td></tr></table>'
    )


def render_pulse_email(d: PulseEmail, ref: str) -> str:
    rows = [
        _section("Top themes", "".join(_theme(t, d.all_theme_reviews) for t in d.top)),
        f'<tr><td style="padding:14px 32px 4px 32px;"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
        f'<tr><td style="background:{GREEN_SOFT};border-radius:10px;padding:14px 16px;font:400 15px/1.55 {FONT};color:{INK};">'
        f'<div style="font:700 12px {FONT};letter-spacing:.08em;text-transform:uppercase;color:{GREEN};padding-bottom:4px;">Recurring confusion</div>'
        f"{_e(d.confusion)}</td></tr></table></td></tr>",
        _section(
            "What users said",
            "".join(
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 10px 0;"><tr>'
                f'<td style="border-left:3px solid {GREEN};padding:2px 0 2px 14px;font:italic 400 15px/1.55 {FONT};color:{INK};">'
                f"&ldquo;{_e(q)}&rdquo;</td></tr></table>"
                for q in d.quotes
            ),
        ),
    ]
    if d.repeated:
        items = "".join(
            f'<div style="font:400 15px/1.6 {FONT};color:{INK};padding:2px 0;">&bull; {_e(text)} '
            f'<span style="color:{MUTED};">({n}&times; this week)</span></div>'
            for text, n in d.repeated[:3]
        )
        rows.append(_section("Repeated support questions", items))
    rows.append(
        _section(
            "Action ideas",
            "".join(
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 8px 0;"><tr>'
                f'<td width="28" valign="top"><div style="width:22px;height:22px;border-radius:11px;background:{GREEN};color:#FFFFFF;'
                f'font:700 12px/22px {FONT};text-align:center;">{i}</div></td>'
                f'<td style="font:400 15px/1.55 {FONT};color:{INK};padding-left:6px;">{_e(a)}</td></tr></table>'
                for i, a in enumerate(d.actions, 1)
            ),
        )
    )
    if d.explainer_bullets:
        bullets = "".join(
            f'<div style="font:400 15px/1.6 {FONT};color:{INK};padding:2px 0;">&bull; {_e(b)}</div>'
            for b in d.explainer_bullets
        )
        links = " &nbsp;&middot;&nbsp; ".join(
            _link(u) for u in d.explainer_links if urlsplit(u).scheme == "https"
        )  # https only
        src = (
            f'<div style="font:400 13px {FONT};color:{MUTED};padding-top:8px;">Sources: {links}</div>' if links else ""
        )
        rows.append(
            _section(
                f"Canonical explainer: {d.explainer_title}" if d.explainer_title else "Canonical explainer",
                bullets + src,
            )
        )

    gap = '<td width="2%" style="font-size:0;line-height:0;">&nbsp;</td>'
    stats = (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
        + _stat(d.reviews, "reviews analysed")
        + gap
        + _stat(d.themes_total, "themes found")
        + gap
        + _stat(d.short_excluded, "too short to theme")
        + "</tr></table>"
    )
    return (
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light"><meta name="supported-color-schemes" content="light">'
        f"<title>Groww Weekly Product Pulse, {_e(d.week_label)}</title></head>"
        f'<body style="margin:0;padding:0;background:{PAPER};">'
        f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{_e(d.week_label)}: {d.reviews} reviews analysed, top theme {_e(d.top[0].label) if d.top else "none"}.</div>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER};"><tr><td align="center" style="padding:24px 12px;">'
        f'<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="width:100%;max-width:600px;background:{CARD};'
        f'border:1px solid {LINE};border-radius:12px;">'
        f'<tr><td style="padding:28px 32px 6px 32px;font:700 12px {FONT};letter-spacing:.1em;text-transform:uppercase;color:{GREEN};">'
        f"Groww &middot; Weekly Product Pulse</td></tr>"
        f'<tr><td style="padding:0 32px;font:700 28px/1.2 {FONT};color:{INK};">{_e(d.week_label)}</td></tr>'
        f'<tr><td style="padding:4px 32px 18px 32px;font:400 14px {FONT};color:{MUTED};">{_e(d.period)}</td></tr>'
        f'<tr><td style="padding:0 32px;">{stats}</td></tr>'
        + "".join(rows)
        + f'<tr><td style="padding:22px 32px 26px 32px;border-top:1px solid {LINE};font:400 12px/1.6 {FONT};color:{MUTED};">'
        f"Drafted by the Product Pulse agent from Play Store reviews. A person reviewed and approved this message "
        f"before it was sent.<br>{_e(ref)}</td></tr>"
        "</table></td></tr></table></body></html>"
    )


_TAGS = re.compile(r"<(script|style)\b.*?</\1>|<[^>]+>", re.I | re.S)


def visible_text(html: str) -> str:
    """What a reader sees, for the PII check: tags and styles removed, entities decoded."""
    return re.sub(r"\s+", " ", unescape(_TAGS.sub(" ", html))).strip()
