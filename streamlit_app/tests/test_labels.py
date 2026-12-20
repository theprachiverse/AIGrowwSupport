"""Display names: backend identifiers become readable text on screen and are never changed underneath.

No Streamlit, database or model is needed here; the module under test is pure.
"""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from streamlit_app import labels  # noqa: E402

BACKEND = ROOT / "backend" / "app"
SNAKE = re.compile(r"\b[a-z]+(?:_[a-z0-9]+)+\b")
UPPER_SNAKE = re.compile(r"\b[A-Z]{2,}(?:_[A-Z0-9]+)+\b")


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("factual_lookup", "Factual Lookup"),
        ("deep_research", "Deep Research"),
        ("policy_check", "Policy Check"),
        ("compliance_check", "Compliance Check"),
        ("agent_routing_trace", "Agent Routing Trace"),
        ("inspect_sources", "Inspect Sources"),
        ("FACTUAL_LOOKUP", "Factual Lookup"),
        ("out_of_domain", "Out of Domain"),
        ("kyc_check", "KYC Check"),
        ("pii_redacted", "PII Redacted"),
        ("GDOC_APPEND_PULSE", "Google Doc Append Pulse"),
    ],
)
def test_title_case_for_names(raw: str, shown: str):
    assert labels.humanize(raw) == shown


def test_sentence_case_and_free_text():
    assert labels.humanize("awaiting_approval", "sentence") == "Awaiting approval"
    assert labels.humanize("pii_redacted", "sentence") == "PII redacted"
    for text in ("What is exit load in a mutual fund?", "Users report slow payments", ""):
        assert labels.humanize(text) == text  # sentences are never reformatted
    assert labels.humanize(None) == ""
    assert labels.humanize("camelCaseName") == "Camel Case Name"


def test_nothing_is_renamed_underneath():
    """Formatting is one-way and pure: the identifier the backend uses is untouched."""
    raw = "REFUSE_ADVICE"
    labels.route(raw)
    assert raw == "REFUSE_ADVICE" and labels.ROUTES["REFUSE_ADVICE"] == "Refuse Advice"


def _literals(pattern: str, *files: str) -> set[str]:
    found: set[str] = set()
    for f in files:
        found |= set(re.findall(pattern, (BACKEND / f).read_text(encoding="utf-8")))
    return found


def test_every_reviewer_flag_the_backend_can_raise_has_a_sentence():
    codes = _literals(r'Flag\(\s*"([a-z_]+)"', "agents/reviewer.py")
    codes |= set(
        re.findall(
            r'"([a-z_]+)"',
            re.search(
                r"code: Literal\[(.*?)\]", (BACKEND / "agents/reviewer.py").read_text(encoding="utf-8"), re.S
            ).group(1),
        )
    )  # type: ignore[union-attr]
    assert len(codes) >= 12
    assert codes <= set(labels.FLAGS), sorted(codes - set(labels.FLAGS))
    for c in codes:
        assert "_" not in labels.flag(c)


def test_every_route_and_action_type_in_the_backend_is_labelled():
    sources = [p.relative_to(BACKEND).as_posix() for p in BACKEND.rglob("*.py") if "migrations" not in p.parts]
    text = "\n".join((BACKEND / p).read_text(encoding="utf-8") for p in sources)
    routes = set(
        re.findall(
            r'"(FACTUAL_LOOKUP|CANONICAL_REUSE|REFUSE_[A-Z]+|OUT_OF_DOMAIN|APP_TROUBLE|FALLBACK_[A-Z_]+|MODEL_REFUSED)"',
            text,
        )
    )
    assert {"FACTUAL_LOOKUP", "CANONICAL_REUSE", "REFUSE_ADVICE", "FALLBACK_NOT_COVERED"} <= routes
    assert routes <= set(labels.ROUTES), sorted(routes - set(labels.ROUTES))
    actions = set(re.findall(r'"((?:GDOC|GMAIL)_[A-Z_]+|PUBLISH_[A-Z_]+)"', text))
    assert {"GDOC_APPEND_PULSE", "PUBLISH_CANONICAL_EXPLAINER"} <= actions
    assert actions <= set(labels.ACTIONS), sorted(actions - set(labels.ACTIONS))
    for v in list(labels.ROUTES.values()) + list(labels.ACTIONS.values()):
        assert not SNAKE.search(v) and not UPPER_SNAKE.search(v)


def test_every_approval_check_is_labelled():
    names = _literals(r'"name": "([a-z_]+)"', "api/actions.py")
    assert {"payload_hash_matches", "no_pii", "ref_marker"} <= names
    for n in names:
        assert labels.check(n) != n and "_" not in labels.check(n)
    assert labels.check("pulse_max_words(250)") == "Pulse within 250 words"
    assert labels.check("max_words(290)") == "Within 290 words"


@pytest.mark.parametrize(
    "status",
    [
        "ready",
        "flagged",
        "approved",
        "rejected",
        "queued",
        "awaiting_approval",
        "executed",
        "needs_verification",
        "pending_approval",
        "published",
        "retired",
        "draft",
        "completed",
        "needs_attention",
    ],
)
def test_statuses_read_as_words(status: str):
    shown = labels.status(status)
    assert "_" not in shown and shown[0].isupper()
    assert labels.status_tone(status) in {"ok", "warn", "err", "neutral", "accent"}
    assert labels.status("executed") == "Approved & executed"  # the wording the screens already used


NOTES = [
    "Route: FACTUAL_LOOKUP · Agents: Orchestrator → Agentic RAG → Reviewer\nWhy: The user asks for a definition of exit load.\n"
    "Retrieval: 4 chunks prefetched + 0 corpus tool calls; no canonical match (best none < 0.80); cited kotak:exit-load-in-mutual-funds:2:bd8f103d\n"
    "Review: 1 flag (unsupported_claim)",
    "Route: REFUSE_ADVICE · Agents: Orchestrator (deterministic guard) → Reviewer\nWhy: deterministic guard advice[0]\nReview: 0 flags",
    "Route: APP_TROUBLE · Agents: Orchestrator (deterministic guard) → Reviewer\nWhy: deterministic app-trouble pattern app_trouble[0]\nReview: 0 flags",
    "Route: CANONICAL_REUSE · Agents: Orchestrator → Agentic RAG (canonical) → Reviewer\nWhy: asks the same thing\n"
    "Retrieval: reused canonical explainer CE-2026-W48-01 (similarity 0.91 ≥ 0.80)\nReview: 2 flags (pii_in_draft, banned_phrase)",
    "Route: FALLBACK_NOT_COVERED · Agents: Orchestrator → Agentic RAG → Reviewer\nWhy: no source covers it\n"
    "Retrieval: 4 chunks prefetched + 1 corpus tool calls; no canonical match (best 0.58 < 0.80); cited groww:mf-charges:0:abcdef12\nReview: 1 flag (other)",
]


@pytest.mark.parametrize("note", NOTES)
def test_routing_trace_never_shows_identifiers(note: str):
    rows = labels.trace(note)
    assert [r[0] for r in rows][:2] == ["Route", "Agents"]
    for label, kind, text in rows:
        shown = labels.route(text) if kind == "route" else text
        assert not SNAKE.search(shown) and not UPPER_SNAKE.search(shown), (label, shown)
        assert not labels.CHUNK_ID.search(shown) and not re.search(r"\[\d+\]", shown), (label, shown)


def test_trace_degrades_to_plain_text():
    assert labels.trace(None) == [] and labels.trace("   ") == []
    assert labels.trace("something unexpected") == [("Note", "text", "something unexpected")]


def test_views_and_components_do_not_format_identifiers_themselves():
    """The point of labels.py is that nobody else does it. A view that needs a name asks labels."""
    offenders = []
    for p in (ROOT / "streamlit_app").rglob("*.py"):
        if p.name in {"labels.py"} or "tests" in p.parts:
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if (
                re.search(r"""\.replace\(\s*["']_["']\s*,\s*["'] ["']\s*\)|\.title\(\)""", line)
                and "role.title()" not in line
            ):
                offenders.append(f"{p.relative_to(ROOT)}:{n}: {line.strip()[:90]}")
    assert not offenders, "\n".join(offenders)


def test_privacy_placeholders_read_as_words():
    assert (
        labels.text("My PAN is [REDACTED_PAN], how do I complete KYC?")
        == "My PAN is [PAN removed], how do I complete KYC?"
    )
    assert (
        labels.text("call [REDACTED_PHONE] or [REDACTED_AADHAAR]") == "call [phone number removed] or [Aadhaar removed]"
    )
    assert labels.text(None) == "" and labels.text("plain question") == "plain question"


def test_a_stale_theme_module_is_reloaded_after_a_redeploy():
    """Community Cloud swaps the files but may keep the process: the old `theme` module then lacks the new functions and the
    page crashes with AttributeError. hotreload.refresh() must notice and reload it."""
    from streamlit_app import hotreload, theme

    assert hotreload.refresh() == []  # nothing changed: nothing reloaded
    del theme.agent_trace  # the symptom: a module object from before the deploy
    theme.SOURCE_HASH = "stale"
    assert hotreload.refresh() == ["theme"]
    assert callable(theme.agent_trace) and theme.SOURCE_HASH == hotreload.source_hash(theme.__file__)
