"""Shared fakes for pipeline tests: scripted LLM client, in-memory corpus store, SQLite session factory."""

import json
import re
from datetime import date
from types import SimpleNamespace as NS
from typing import Any

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.llm import client as llm
from app.retrieval import embed
from app.retrieval.search import Hit
from app.retrieval.sources import allowlist_from_corpus

E0 = [1.0] + [0.0] * 383
LINKS = {
    "https://www.mutualfundssahihai.com/en/mutual-funds-basics": "MF basics",
    "https://www.mutualfundssahihai.com/en/how-lodge-complaint-sebi": "Complaints",
}
H1 = Hit("c1", "https://www.amfiindia.com/exit-load-explained", "Exit load explained",
         "Exit load is a fee charged when units are redeemed early. A typical exit load is 1% if redeemed within 12 months.",
         1, "page", "amfi", as_of=date(2026, 12, 1))  # fmt: skip
H2 = Hit("c2", "https://www.sebi.gov.in/kyc-rules", "KYC rules", "KYC is mandatory before investing in mutual funds.",
         1, "page", "sebi", as_of=date(2026, 11, 20))  # fmt: skip


class FakeStore:
    def __init__(self) -> None:
        self.hits = {h.chunk_id: h for h in (H1, H2)}

    def search(self, q: str, k: int = 5, *, scheme: str | None = None, **_: Any) -> list[Hit]:
        ranked = sorted(self.hits.values(), key=lambda h: -sum(w in h.text.lower() for w in q.lower().split()))
        return ranked[:k]

    def get(self, cid: str) -> Hit | None:
        return self.hits.get(cid)

    def neighbours(self, cid: str, n: int = 1) -> list[Hit]:
        return []

    def vector(self, cid: str) -> list[float]:
        return E0


def resp(content: list[Any], stop: str = "end_turn") -> Any:
    return NS(content=content, stop_reason=stop, stop_details=None, _request_id="req_x",
              usage=NS(input_tokens=1, output_tokens=1, cache_read_input_tokens=0))  # fmt: skip


def text(s: str) -> Any:
    return resp([NS(type="text", text=s)])


def tool_use(name: str, **inp: Any) -> Any:
    return resp([NS(type="tool_use", id=f"tu_{name}", name=name, input=inp)], stop="tool_use")


class Script:
    """Behaviour of the scripted model, per role. Override attributes in a test."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.classify = lambda q: {"intent": "factual", "topic": "exit_load", "scheme": None,
                                   "canonical_question": "What is exit load?", "reason": "factual exit_load question"}  # fmt: skip
        self.sentences = [
            "Exit load is a fee charged when units are redeemed early.",
            "A typical exit load is 1% if redeemed within 12 months.",
        ]
        self.rag_mode = "answer"  # answer | not_covered | bad_number | refuse
        self.review = lambda draft: {"compliant": True, "flags": []}
        self.classify_refuses = False
        self.duplicate_labels = False
        self.pulse_words = 0
        self.explainer_single_source = False
        self.category_for: dict[
            str, str
        ] = {}  # topic word -> category the labeller returns (to force same-category themes)
        self.explainer_relevant = True  # the independent relevance judge's verdict
        self.relevance_sequence: list[bool] = []  # per-call verdicts, consumed first (then explainer_relevant applies)
        self.explainer_off_topic: list[int] = []  # bullets (1-based) the judge flags as off-topic

    def _rag(self, kw: dict[str, Any]) -> Any:
        msgs = kw["messages"]
        results = [b for m in msgs if m["role"] == "user" and isinstance(m["content"], list) for b in m["content"]]
        if self.rag_mode == "refuse":
            return NS(content=[], stop_reason="refusal", stop_details=NS(category="cyber"), _request_id="r", usage=None)
        if not results:
            if self.rag_mode == "not_covered":
                return tool_use("search_corpus", query="unknowable thing", scheme=None)
            if kw["tools"][0]["name"] == "read_canonical":
                return tool_use("read_canonical", explainer_id=1)
            return tool_use("search_corpus", query="exit load", scheme=None)
        if self.rag_mode == "not_covered":
            return text(json.dumps({"status": "not_covered", "answer_sentences": [], "citation_chunk_id": None,
                                    "claims": [], "docs_searched": ["Exit load explained"]}))  # fmt: skip
        sentences = list(self.sentences)
        if self.rag_mode == "bad_number":
            sentences = ["The exit load is 7% in the first week."]
        cid = "c1"
        return text(json.dumps({"status": "answered", "answer_sentences": sentences, "citation_chunk_id": cid,
                                "claims": [{"text": sentences[0], "chunk_id": cid}], "docs_searched": ["Exit load explained"]}))  # fmt: skip

    # ----- weekly roles -----
    def _weekly(self, system: str, kw: dict[str, Any]) -> Any | None:
        user = kw["messages"][0]["content"] if isinstance(kw["messages"][0]["content"], str) else ""
        if system.startswith("You label one cluster"):
            self.calls.append("label")
            kw_terms = [w for w in ("kyc", "payment", "withdraw", "crash") if w in user.lower()]
            word = kw_terms[0] if kw_terms else "other"
            cat = {"kyc": "kyc", "payment": "payments", "withdraw": "withdrawals", "crash": "app_performance"}.get(
                word, "other"
            )
            cat = self.category_for.get(word, cat)
            if self.duplicate_labels:
                word = "same"
            return text(
                json.dumps(
                    {
                        "label": cat,
                        "display_name": f"{word.title()} issues",
                        "description": f"Users report {word} problems.",
                    }
                )
            )
        if system.startswith("You read app store reviews"):
            self.calls.append("confusion")
            first = re.search(r"Theme (\d+)", user)
            ids = [int(x) for x in re.findall(r"\[(\d+)\]", user.split("Theme", 2)[1])][:4]
            return text(
                json.dumps(
                    {
                        "statement": "Why is the exit load charged on redemption?"
                        if "Already tried" in user
                        else "Why does the withdrawal take so long to arrive?",
                        "theme_id": int(first.group(1)),
                        "evidence_review_ids": ids,
                    }
                )
            )
        if system.startswith("You write the parts"):
            self.calls.append("pulse")
            n_themes = len(re.findall(r"^\d+\. ", user.split("Recurring confusion")[0], re.M))
            cand = [int(x) for x in re.findall(r"^\[(\d+)\]", user.split("Quote candidates:")[1], re.M)]
            quotes = cand[:3]
            filler = " word" * self.pulse_words
            return text(json.dumps({"theme_lines": [f"Users report problem {i}{filler}" for i in range(n_themes)], "confusion_line": "Withdrawal timing is unclear.",
                                    "quote_review_ids": quotes, "actions": ["Explain withdrawal timing in app", "Add a status tracker", "Clarify KYC steps"]}))  # fmt: skip
        if system.startswith("You check whether a drafted explainer"):
            self.calls.append("relevance")
            relevant = self.relevance_sequence.pop(0) if self.relevance_sequence else self.explainer_relevant
            return text(json.dumps({"directly_answers": relevant,
                                    "reason": "bullets are about a different subject",
                                    "off_topic_bullets": self.explainer_off_topic}))  # fmt: skip
        if system.startswith("You write a canonical factual explainer"):
            self.calls.append("explainer")
            assert not kw.get("tools"), "the weekly explainer is a tool-free call: retrieval happens in code"
            assert "[chunk_id: c1]" in kw["messages"][0]["content"], "the excerpts are in the prompt"
            bullets = [{"text": "A typical exit load is 1% if redeemed within 12 months.", "chunk_id": "c1"},
                       {"text": "KYC is mandatory before investing in mutual funds.", "chunk_id": "c2"}]  # fmt: skip
            if self.explainer_single_source:
                bullets = bullets[:1]
            return text(json.dumps({"title": "Withdrawal and exit load basics", "bullets": bullets}))
        return None

    def create(self, **kw: Any) -> Any:
        system = kw["system"][0]["text"]
        weekly = self._weekly(system, kw)
        if weekly is not None:
            return weekly
        if system.startswith("You route questions"):
            self.calls.append("orchestrator")
            if self.classify_refuses:
                return NS(
                    content=[], stop_reason="refusal", stop_details=NS(category="cyber"), _request_id="r", usage=None
                )
            return text(json.dumps(self.classify(kw["messages"][0]["content"])))
        if system.startswith("You are a compliance reviewer"):
            self.calls.append("reviewer")
            return text(json.dumps(self.review(kw["messages"][0]["content"])))
        self.calls.append("rag")
        return self._rag(kw)


TOPICS = ("kyc", "payment", "withdraw", "crash")


def fake_embed_passages(texts: list[str], batch_size: int = 64) -> list[list[float]]:
    out = []
    for tx in texts:
        v = [0.0] * 384
        k = next((j for j, w in enumerate(TOPICS) if w in tx.lower()), 4)
        v[k] = 1.0
        v[10 + (hash(tx) % 50)] = 0.05  # small deterministic-per-process noise
        out.append(v)
    return out


@pytest.fixture
def script(monkeypatch):
    s = Script()
    llm.set_client(NS(beta=NS(messages=NS(create=s.create))))
    monkeypatch.setattr(embed, "embed_query", lambda q: list(E0))
    monkeypatch.setattr(embed, "embed_passages", fake_embed_passages)
    monkeypatch.setattr("app.llm.trace.make_session_factory", lambda *_: lambda: None)  # traces go through session=...
    yield s
    llm.set_client(None)


def _postgres_factory(url: str):
    """TEST_DATABASE_URL=postgresql+psycopg://... runs the suite on a database prepared with `alembic upgrade head`."""
    from sqlalchemy import text

    engine = create_engine(url)
    names = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as c:
        c.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    return sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def factory():
    import os

    if os.environ.get("TEST_DATABASE_URL"):
        return _postgres_factory(os.environ["TEST_DATABASE_URL"])
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _fk(c, _r):
        c.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def store():
    return FakeStore()


@pytest.fixture
def allowlist(store):
    return allowlist_from_corpus({**{h.url: h.title for h in store.hits.values()}, **LINKS}, strict=True)
