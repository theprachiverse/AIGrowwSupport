"""Refusal / fallback / out-of-domain templates and answer rendering (impl 9.4).

Every route renders a body, exactly ONE citation link and a footer, so one validator covers all routes.
Template links come from config/policy.yaml `template_links` and must be allowlisted.
"""

import re
from dataclasses import dataclass
from datetime import date

from .policy import Policy, get_policy

FOOTER = "Last updated: {date} · Facts only, not investment advice."

REFUSE_ADVICE = (
    "I can only share factual information from official documents, so I can't advise on whether to invest, "
    "compare fund performance, or estimate returns. "
    "For guidance on choosing funds, please see the investor education material at the link below."
)
REFUSE_ACCOUNT = (
    "For your security, I can't look up or discuss personal account details here. "
    "Please use the official help page linked below, or contact support from inside the app."
)
OUT_OF_DOMAIN = (
    "I can help only with factual questions about mutual funds, KYC and using the platform. "
    "The link below has general investor information."
)
APP_TROUBLE = (
    "I can't see your account or fix technical faults from here. "
    "Please update the app to the latest version, close and reopen it, check your internet connection, and try again. "
    "If it still fails, contact support from the Help section inside the app, or use the link below for help with complaints."
)
NOT_COVERED = (
    "I couldn't find this in the official documents I searched: {docs}. "
    "Please check the official material at the link below."
)
MODEL_REFUSED = "I'm not able to answer this one. Please see the official material at the link below."

TEMPLATE_BY_ROUTE = {
    "REFUSE_ADVICE": REFUSE_ADVICE,
    "REFUSE_ACCOUNT": REFUSE_ACCOUNT,
    "OUT_OF_DOMAIN": OUT_OF_DOMAIN,
    "APP_TROUBLE": APP_TROUBLE,
}


@dataclass(frozen=True)
class RenderedDraft:
    body: str
    citation_url: str
    footer: str


_TITLE_MAX = 70


def clean_title(title: str) -> str:
    """A document title made safe to list inside one sentence.

    Page titles carry '?', '!', '. ' and leading '::', each of which the sentence counter reads as a sentence end: a
    not-covered reply listing "How can i Stop my SIP in Mutual Fund? Easy 5 steps" came out as 4 sentences against the
    cap of 3. Dashes keep the words and remove the stops."""
    t = re.sub(r"\s+", " ", title).strip()
    t = re.sub(r"^[\W_]+", "", t)  # leading '::', '|', quotes
    t = re.sub(r"\s*[?!]+(?=\s*(\||$))", "", t)  # a closing mark: "Stop my SIP? | Groww" -> "Stop my SIP | Groww"
    t = re.sub(r"\s*[?!]+\s*", " – ", t)  # a mark inside a title
    t = re.sub(r"\.(?=\s|$)\s*", " – ", t)  # a full stop inside a title
    t = re.sub(r"(\s*–\s*)+$", "", t).strip(" |:;,")
    if len(t) > _TITLE_MAX:
        t = (
            t[:_TITLE_MAX].rsplit(" ", 1)[0].rstrip(" |:;,–-")
        )  # cut on a word; titles are separated by ';' so no ellipsis
    return t


def footer_for(d: date) -> str:
    return FOOTER.format(date=d.strftime("%d %b %Y"))


def render_answer(sentences: list[str], url: str, page: int | None, as_of: date) -> RenderedDraft:
    body = " ".join(s.strip() for s in sentences if s.strip())
    return RenderedDraft(body, url + (f"#page={page}" if page else ""), footer_for(as_of))


def render_template(
    route: str, today: date, *, docs: list[str] | None = None, policy: Policy | None = None
) -> RenderedDraft:
    pol = policy or get_policy()
    if route == "FALLBACK_NOT_COVERED":
        titles = [c for c in (clean_title(d) for d in (docs or [])) if c]
        listed = "; ".join(dict.fromkeys(titles[:3])) or "the official corpus"
        body = NOT_COVERED.format(docs=listed)
    elif route == "MODEL_REFUSED":
        body = MODEL_REFUSED
    else:
        body = TEMPLATE_BY_ROUTE[route]
    link_key = "REFUSE_ADVICE" if route == "MODEL_REFUSED" else route
    return RenderedDraft(body, pol.template_links[link_key], footer_for(today))
