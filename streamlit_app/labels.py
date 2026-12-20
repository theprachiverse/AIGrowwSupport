"""Display names: the one place where backend identifiers become words a person reads.

The backend keeps its identifiers (routes like FACTUAL_LOOKUP, statuses like awaiting_approval, flag codes like
user_asked_for_advice, action types like GDOC_APPEND_PULSE). Nothing here changes them, renames a concept or touches an API
payload: a value goes in, text for the screen comes out. Views and components call these functions and never reformat an
identifier themselves (`tests/test_app.py` fails if a view does `.replace("_", " ")`).

Rules
- Names of agents, routes, actions and navigation items: Title Case ("Factual Lookup", "Agent Routing Trace").
- Statuses and descriptions: sentence case ("Awaiting approval").
- Acronyms stay upper case (PII, RAG, KYC); small words stay lower case inside a name ("Out of Domain").
- An identifier we have no entry for is still made readable by `humanize`, so a new backend value can never reach the screen
  as snake_case.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Literal

SOURCE_HASH = hashlib.sha1(Path(__file__).read_bytes()).hexdigest()  # noqa: S324 - lets hotreload.refresh() see a stale import

ACRONYMS = {
    "ai", "amc", "amfi", "api", "csv", "ce", "faq", "html", "id", "iso", "kyc", "llm", "mcp", "nav", "pan", "pdf", "pii",
    "rag", "sebi", "sip", "url", "ui", "otp", "ltcg", "stcg", "elss", "nfo", "ipo", "hdfc", "kotak", "sbi", "icici", "uti",
}  # fmt: skip
SMALL = {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "or", "the", "to", "vs"}
SPECIAL_WORDS = {
    "gdoc": "Google Doc",
    "gmail": "Gmail",
    "groww": "Groww",
    "kotak": "Kotak",
    "hdfc": "HDFC",
    "sbi": "SBI",
}

Case = Literal["title", "sentence"]


def humanize(raw: object, case: Case = "title") -> str:
    """snake_case / kebab-case / UPPER_SNAKE / camelCase -> readable words. Free text passes through unchanged."""
    s = "" if raw is None else str(raw).strip()
    if not s:
        return ""
    looks_like_identifier = (
        bool(re.fullmatch(r"[A-Za-z0-9]+([_\-][A-Za-z0-9]+)*|[a-z]+([A-Z][a-z0-9]+)+", s)) and " " not in s
    )
    if not looks_like_identifier:
        return s
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", s)  # camelCase
    words = re.split(r"[_\-\s]+", s)
    out: list[str] = []
    for i, w in enumerate(words):
        lw = w.lower()
        if lw in SPECIAL_WORDS:
            out.append(SPECIAL_WORDS[lw])
        elif lw in ACRONYMS:
            out.append(w.upper())
        elif case == "sentence":
            out.append(lw.capitalize() if i == 0 else lw)
        elif i > 0 and lw in SMALL:
            out.append(lw)
        else:
            out.append(lw.capitalize())
    return " ".join(out)


# ---------------------------------------------------------------- routes (response loop)
ROUTES = {
    "FACTUAL_LOOKUP": "Factual Lookup",
    "CANONICAL_REUSE": "Canonical Reuse",
    "REFUSE_ADVICE": "Refuse Advice",
    "REFUSE_ACCOUNT": "Refuse Account",
    "OUT_OF_DOMAIN": "Out of Domain",
    "APP_TROUBLE": "App Trouble",
    "FALLBACK_NOT_COVERED": "Fallback Not Covered",
    "MODEL_REFUSED": "Model Refused",
}
ROUTE_TONE = {"FACTUAL_LOOKUP": "accent", "CANONICAL_REUSE": "info"}
VERIFIED = {"CANONICAL_REUSE": "Verified canonical match", "FACTUAL_LOOKUP": "Verified factual match"}


def route(value: object) -> str:
    return ROUTES.get(str(value), humanize(value))


# ---------------------------------------------------------------- statuses (drafts, actions, explainers, runs, pulse)
STATUS_TEXT = {
    "executed": "Approved & executed",
    "awaiting_approval": "Awaiting approval",
    "pending_approval": "Pending approval",
    "needs_verification": "Needs verification",
    "needs_attention": "Needs attention",
}
STATUS_TONE = {
    "ready": "ok", "approved": "ok", "executed": "ok", "published": "ok", "completed": "ok", "validated": "ok", "done": "ok",
    "flagged": "err", "failed": "err", "needs_attention": "err", "dead": "err",
    "queued": "warn", "awaiting_approval": "warn", "needs_verification": "warn", "pending_approval": "warn",
    "running": "accent", "executing": "accent", "rejected": "neutral", "retired": "neutral", "draft": "neutral",
}  # fmt: skip


def status(value: object) -> str:
    return STATUS_TEXT.get(str(value), humanize(value, "sentence"))


def status_tone(value: object) -> str:
    return STATUS_TONE.get(str(value), "neutral")


# ---------------------------------------------------------------- approval actions
ACTIONS = {
    "GDOC_APPEND_PULSE": "Append Weekly Pulse to Google Doc",
    "GDOC_APPEND_EXPLAINER": "Append Canonical Explainer to Google Doc",
    "GMAIL_DRAFT_PULSE": "Create Gmail Draft for Growth Team",
    "GMAIL_SEND_PULSE": "Send Pulse Email to Growth Team",
    "PUBLISH_CANONICAL_EXPLAINER": "Publish Canonical Explainer",
}
DESTINATIONS = {"google_doc": "Google Doc", "gmail_draft": "Gmail draft", "gmail_send": "Gmail send"}


def action(value: object) -> str:
    return ACTIONS.get(str(value), humanize(value))


def destination(kind: object) -> str:
    return DESTINATIONS.get(str(kind), "Canonical RAG (internal)")


# ---------------------------------------------------------------- reviewer flags and approval checks
FLAGS = {
    "user_asked_for_advice": "User asked for advice",
    "pii_redacted": "PII removed from question",
    "pii_in_draft": "PII detected in draft",
    "pii_blocked": "Blocked: PII in question",
    "model_refused": "Model refused to answer",
    "unsupported_number": "A number is not in the cited source",
    "unsupported_claim": "Claim not supported by the cited source",
    "source_not_allowed": "Citation is not on the allowlist",
    "banned_phrase": "Banned phrase in reply",
    "url_in_body": "URL in the reply body",
    "too_long": "More than 3 sentences",
    "footer_invalid": "Footer format is invalid",
    "implicit_advice": "Implicit advice",
    "suitability": "Suitability advice",
    "comparative": "Performance comparison",
    "forward_looking": "Forward-looking statement",
    "tone": "Tone",
    "other": "Reviewer marked the reply non-compliant",
}


def flag(code: object, message: object = "") -> str:
    """The sentence shown for a reviewer flag. Our own wording wins; the backend message is only a fallback."""
    c = str(code)
    if c in FLAGS:
        return FLAGS[c]
    m = str(message or "").strip()
    return m if m and m != c else humanize(code, "sentence")


CHECKS = {
    "payload_hash_matches": "Payload hash matches",
    "html_inert": "Email HTML is inert (no script, form or frame)",
    "html_ref_marker": "Email carries its reference marker",
    "html_no_pii": "Email contains no PII",
    "no_pii": "Contains no PII",
    "ref_marker": "Reference marker present",
}


def check(name: object) -> str:
    n = str(name)
    if n in CHECKS:
        return CHECKS[n]
    m = re.fullmatch(r"(pulse_max_words|max_words)\((\d+)\)", n)
    if m:
        return f"Pulse within {m.group(2)} words" if m.group(1) == "pulse_max_words" else f"Within {m.group(2)} words"
    return humanize(name, "sentence")


# ---------------------------------------------------------------- weekly loop steps, sources
def step(value: object) -> str:
    return humanize(value, "sentence") or "Queued"


def source_kind(value: object) -> str:
    return humanize(value)


def volatility(value: object) -> str:
    return humanize(value)


# ---------------------------------------------------------------- user-written text
REDACTION = re.compile(r"\[REDACTED_([A-Z]+)\]")


def text(value: object) -> str:
    """Text a person wrote, with the privacy firewall's placeholders made readable: [REDACTED_PAN] -> [PAN removed]."""
    return REDACTION.sub(lambda m: f"[{_redaction_name(m.group(1))} removed]", "" if value is None else str(value))


def _redaction_name(code: str) -> str:
    return {
        "PAN": "PAN",
        "OTP": "OTP",
        "AADHAAR": "Aadhaar",
        "PHONE": "phone number",
        "EMAIL": "email",
        "ACCOUNT": "account number",
    }.get(code, humanize(code, "sentence").lower())


# ---------------------------------------------------------------- the Agent Routing Trace
CHUNK_ID = re.compile(r"\b([a-z0-9][a-z0-9_\-]*):([a-z0-9][a-z0-9_\-]*):(\d+):([0-9a-f]{6,})\b")
RULE_REF = re.compile(r"\b([a-z][a-z_]+)\[(\d+)\]")


def chunk(chunk_id: str) -> str:
    """'kotak:exit-load-in-mutual-funds:2:bd8f103d' -> 'Kotak, Exit load in mutual funds (passage 3)'."""
    m = CHUNK_ID.fullmatch(chunk_id.strip())
    if not m:
        return chunk_id
    publisher, doc, n, _ = m.groups()
    return f"{SPECIAL_WORDS.get(publisher, humanize(publisher))}, {humanize(doc, 'sentence')} (passage {int(n) + 1})"


def _prose(text: str) -> str:
    """Rewrite identifiers embedded in a sentence of the routing note."""
    text = CHUNK_ID.sub(lambda m: chunk(m.group(0)), text)
    if m := re.fullmatch(r"deterministic ([a-z\- ]+?) ([a-z_]+)\[(\d+)\]", text.strip()):
        return f"Deterministic {m[1]} matched: {humanize(m[2], 'sentence').lower()}, rule {int(m[3]) + 1}"
    text = RULE_REF.sub(lambda m: f"{humanize(m.group(1), 'sentence').lower()}, rule {int(m.group(2)) + 1}", text)
    text = re.sub(r"no canonical match \(best none < [\d.]+\)", "no canonical explainer matched", text)
    text = re.sub(
        r"no canonical match \(best ([\d.]+) < ([\d.]+)\)",
        r"no canonical explainer matched (best similarity \1, needs \2)",
        text,
    )
    return text


def trace(note: str | None) -> list[tuple[str, str, str]]:
    """Parse the routing note the backend writes into [(label, kind, text)] rows for display.

    kind: "route" (text is the raw route code, render as a chip), "agents" (text is 'A > B > C'), "flags" (text is a
    comma list of display sentences), or "text". Anything unparseable comes back as one plain row, never as an error.
    """
    if not note or not note.strip():
        return []
    rows: list[tuple[str, str, str]] = []
    for line in note.strip().splitlines():
        line = line.strip()
        if m := re.match(r"Route:\s*(?P<route>[A-Z_]+)\s*·\s*Agents:\s*(?P<agents>.+)$", line):
            rows.append(("Route", "route", m["route"]))
            rows.append(("Agents", "agents", m["agents"].replace("→", ">")))
        elif m := re.match(r"Why:\s*(.+)$", line):
            rows.append(("Why", "text", _prose(m[1])))
        elif m := re.match(r"Retrieval:\s*(.+)$", line):
            rows.append(("Retrieval", "text", _prose(m[1])))
        elif m := re.match(r"Review:\s*(\d+) flags?(?:\s*\((.+)\))?$", line):
            n, codes = int(m[1]), m[2]
            rows.append(
                (
                    "Review",
                    "flags" if codes else "text",
                    ", ".join(flag(c.strip()) for c in codes.split(",")) if codes else "No flags",
                )
            )
            if not codes and n:
                rows[-1] = ("Review", "text", f"{n} flag{'s' if n != 1 else ''}")
        else:
            rows.append(("Note", "text", _prose(line)))
    return rows
