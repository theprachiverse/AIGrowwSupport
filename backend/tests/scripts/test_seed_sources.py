from sqlalchemy import select

from app.db.models import Source
from app.scripts.seed_sources import load_featured, publisher_of, seed


def test_featured_list_has_eight_groww_links_and_valid_rows():
    entries = load_featured()
    urls = [e["url"] for e in entries]
    assert len(urls) == len(set(urls))
    assert sum(publisher_of(u) == "GROWW" for u in urls) == 8  # 5 approved 2026-12-18 + 3 approved 2026-12-20
    assert {publisher_of(u) for u in urls} == {"GROWW", "AMC", "AMFI", "SEBI"}
    assert all(e["kind"] in {"corpus", "educational"} for e in entries)


def test_seed_is_idempotent_and_refuses_non_citable_urls(factory):
    entries = load_featured()
    with factory() as s, s.begin():
        added, refused = seed(s, entries, None)
        assert added == len(entries) and not refused
        assert seed(s, entries, None) == (0, [])
        assert s.scalars(select(Source).where(Source.publisher == "GROWW")).all().__len__() == 8
    with factory() as s, s.begin():
        added, refused = seed(s, [{"url": "https://groww.in/blog/not-citable", "title": "x"}], citable=set())
        assert added == 0 and refused == ["https://groww.in/blog/not-citable"]


def test_seed_records_the_index_fetch_date_as_last_checked(factory):
    entries = load_featured()[:2]
    dates = {entries[0]["url"]: "2026-12-06", entries[1]["url"]: None}
    with factory() as s, s.begin():
        seed(s, entries, dates)
    with factory() as s, s.begin():
        rows = {r.url: r for r in s.scalars(select(Source))}
        assert rows[entries[0]["url"]].last_checked_at.date().isoformat() == "2026-12-06"
        assert rows[entries[1]["url"]].last_checked_at is None
        seed(
            s, entries, {entries[1]["url"]: "2026-12-18"}
        )  # an existing row with no date is filled in, never overwritten
        seed(s, entries, {entries[0]["url"]: "2026-12-19"})
        s.flush()
        rows = {r.url: r for r in s.scalars(select(Source))}
        assert rows[entries[1]["url"]].last_checked_at.date().isoformat() == "2026-12-18"
        assert rows[entries[0]["url"]].last_checked_at.date().isoformat() == "2026-12-06"
