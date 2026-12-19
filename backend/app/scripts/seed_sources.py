"""Put the featured citable sources (config/featured_sources.yaml) into the `sources` table so the Sources page is
not empty on a fresh system. Idempotent: a URL already present is left alone (answers add rows as they cite pages).

    cd backend && uv run python -m app.scripts.seed_sources

Every URL must be a tier-1 (citable) page of the local index; anything else is refused, never listed.
"""

import sys
from collections.abc import Mapping
from datetime import UTC, datetime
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


def citable_urls() -> dict[str, str | None]:
    """Tier-1 URL -> the date the index fetched it (the source's honest "last checked")."""
    from app.retrieval.runtime import get_store

    out: dict[str, str | None] = {}
    for m in get_store().meta:
        if m["tier"] == 1:
            out[m["url"]] = max(filter(None, (out.get(m["url"]), m.get("as_of"))), default=None)
    return out


def _checked(as_of: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(as_of).replace(tzinfo=UTC) if as_of else None
    except ValueError:
        return None


def seed(
    session, entries: list[dict[str, str]], citable: Mapping[str, str | None] | set[str] | None
) -> tuple[int, list[str]]:
    """Insert missing rows. `citable=None` skips the tier-1 check (tests). Returns (added, refused urls).
    When `citable` maps URL -> fetch date, each row's last_checked_at is set to it (also filled in on existing rows)."""
    added, refused = 0, []
    for e in entries:
        url = e["url"]
        if citable is not None and url not in citable:
            refused.append(url)
            continue
        checked = _checked(citable.get(url)) if isinstance(citable, Mapping) else None
        existing = session.scalars(select(Source).where(Source.url == url)).first()
        if existing:
            if checked and existing.last_checked_at is None:
                existing.last_checked_at = checked
            continue
        session.add(
            Source(
                id=source_id_for(url), url=url, title=e["title"][:300], publisher=publisher_of(url),
                kind=e.get("kind", "corpus"), format="pdf" if url.lower().endswith(".pdf") else "html",
                refresh_mode="manual", volatility=e.get("volatility", "stable"), m1_status="to_confirm",
                last_checked_at=checked,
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
