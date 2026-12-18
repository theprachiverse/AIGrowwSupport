from sqlalchemy import select

from app.db.models import Source
from app.scripts.seed_sources import load_featured, publisher_of, seed


def test_featured_list_has_five_groww_links_and_valid_rows():
    entries = load_featured()
    urls = [e["url"] for e in entries]
    assert len(urls) == len(set(urls))
    assert sum(publisher_of(u) == "GROWW" for u in urls) == 5
    assert {publisher_of(u) for u in urls} == {"GROWW", "AMC", "AMFI", "SEBI"}
    assert all(e["kind"] in {"corpus", "educational"} for e in entries)


def test_seed_is_idempotent_and_refuses_non_citable_urls(factory):
    entries = load_featured()
    with factory() as s, s.begin():
        added, refused = seed(s, entries, None)
        assert added == len(entries) and not refused
        assert seed(s, entries, None) == (0, [])
        assert s.scalars(select(Source).where(Source.publisher == "GROWW")).all().__len__() == 5
    with factory() as s, s.begin():
        added, refused = seed(s, [{"url": "https://groww.in/blog/not-citable", "title": "x"}], citable=set())
        assert added == 0 and refused == ["https://groww.in/blog/not-citable"]
