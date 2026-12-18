"""Put the featured citable sources (config/featured_sources.yaml) into the `sources` table so the Sources page is
not empty on a fresh system. Idempotent: a URL already present is left alone (answers add rows as they cite pages).

    cd backend && uv run python -m app.scripts.seed_sources

Every URL must be a tier-1 (citable) page of the local index; anything else is refused, never listed.
"""

import sys
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from sqlalchemy import select

from app.db.base import make_session_factory
from app.db.models import Source
from app.retrieval.persist import _PUBLISHERS, source_id_for

FEATURED = Path(__file__).resolve().parents[2] / "config" / "featured_sources.yaml"


def publisher_of(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower()
    return next((p for h, p in _PUBLISHERS if host.endswith(h)), "AMC")


def load_featured(path: Path = FEATURED) -> list[dict[str, str]]:
    return list(yaml.safe_load(path.read_text(encoding="utf-8"))["sources"])


def citable_urls() -> set[str]:
    from app.retrieval.runtime import get_store

    return {m["url"] for m in get_store().meta if m["tier"] == 1}


def seed(session, entries: list[dict[str, str]], citable: set[str] | None) -> tuple[int, list[str]]:
    """Insert missing rows. `citable=None` skips the tier-1 check (tests). Returns (added, refused urls)."""
    added, refused = 0, []
    for e in entries:
        url = e["url"]
        if citable is not None and url not in citable:
            refused.append(url)
            continue
        if session.scalars(select(Source).where(Source.url == url)).first():
            continue
        session.add(
            Source(
                id=source_id_for(url), url=url, title=e["title"][:300], publisher=publisher_of(url),
                kind=e.get("kind", "corpus"), format="pdf" if url.lower().endswith(".pdf") else "html",
                refresh_mode="manual", volatility=e.get("volatility", "stable"), m1_status="to_confirm",
            )
        )  # fmt: skip
        added += 1
    session.flush()
    return added, refused


def main() -> None:
    entries = load_featured()
    with make_session_factory()() as s, s.begin():
        added, refused = seed(s, entries, citable_urls())
    print(f"featured={len(entries)} added={added} refused_not_tier1={len(refused)}")
    for u in refused:
        print(f"  refused (not a tier-1 page of the index): {u}")
    if refused:
        sys.exit(1)


if __name__ == "__main__":
    main()
