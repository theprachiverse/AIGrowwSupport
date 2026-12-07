"""Shared fakes for pipeline tests: scripted LLM client, in-memory corpus store, SQLite session factory."""

import json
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

    def create(self, **kw: Any) -> Any:
        system = kw["system"][0]["text"]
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


@pytest.fixture
def script(monkeypatch):
    s = Script()
    llm.set_client(NS(beta=NS(messages=NS(create=s.create))))
    monkeypatch.setattr(embed, "embed_query", lambda q: list(E0))
    monkeypatch.setattr("app.llm.trace.make_session_factory", lambda *_: lambda: None)  # traces go through session=...
    yield s
    llm.set_client(None)


@pytest.fixture
def factory():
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
