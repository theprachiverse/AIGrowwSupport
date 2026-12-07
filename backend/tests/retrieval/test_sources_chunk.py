"""Phase 3: allowlist rules (impl 7 tests) and chunking."""

import pytest
import yaml

from app.retrieval.chunk import chunk_document, chunk_id, split_text
from app.retrieval.sources import Allowlist, SourcesConfig, load_allowlist

CFG = {
    "allowed_domains": ["hdfcfund.com", "amfiindia.com", "sebi.gov.in", "groww.in"],
    "schemes": [{"name": "HDFC Mid Cap Fund", "aliases": ["HDFC Mid-Cap Opportunities Fund"]}],
    "sources": [
        {"id": "kim", "url": "https://files.hdfcfund.com/s3fs-public/KIM.pdf", "title": "KIM", "publisher": "AMC",
         "kind": "corpus", "format": "pdf"},
        {"id": "edu", "url": "https://groww.in/p/mutual-funds", "title": "MF basics", "publisher": "GROWW",
         "kind": "educational", "topics": ["advice_refusal"]},
    ],
}  # fmt: skip


def allow(cfg=None) -> Allowlist:
    return Allowlist(SourcesConfig.model_validate(cfg or CFG))


def test_exact_match_and_page_suffix():
    a = allow()
    assert a.is_allowed("https://files.hdfcfund.com/s3fs-public/KIM.pdf")
    assert a.is_allowed("https://files.hdfcfund.com/s3fs-public/KIM.pdf#page=4")


@pytest.mark.parametrize(
    "url",
    [
        "https://groww.in/blog/some-blog",  # unlisted page on an allowed domain
        "https://hdfcfund.com.evil.io/s3fs-public/KIM.pdf",  # lookalike domain
        "https://evil.io/?u=https://groww.in/p/mutual-funds",
        "http://files.hdfcfund.com/s3fs-public/KIM.pdf",  # different scheme is a different URL
        "",
    ],
)
def test_rejects_everything_not_listed(url):
    assert not allow().is_allowed(url)


def test_portal_and_wrong_domain_and_duplicates_are_rejected_at_load():
    def with_source(**kw):
        base = dict(CFG["sources"][0])
        return {**CFG, "sources": [{**base, **kw}]}

    for bad in ("https://groww.in/", "https://groww.in/help", "https://hdfcfund.com/downloads"):
        with pytest.raises(ValueError):
            allow(with_source(url=bad))
    with pytest.raises(ValueError, match="domain"):
        allow(with_source(url="https://example.com/doc.pdf"))
    with pytest.raises(ValueError):
        allow(with_source(url="https://groww.in/p/x#page=2"))
    with pytest.raises(ValueError, match="duplicate"):
        allow({**CFG, "sources": [CFG["sources"][0], {**CFG["sources"][0], "id": "kim2"}]})


def test_educational_link_and_canonical_scheme():
    a = allow()
    assert a.educational_link("advice_refusal") == "https://groww.in/p/mutual-funds"
    assert a.educational_link("anything") == "https://groww.in/p/mutual-funds"
    assert a.canonical_scheme("hdfc mid-cap opportunities fund") == "HDFC Mid Cap Fund"
    assert a.canonical_scheme("Unknown Fund") is None


def test_shipped_sources_yaml_loads_and_is_empty_until_the_owner_supplies_m1():
    a = load_allowlist()
    assert a.config.sources == [] and "groww.in" in a.config.allowed_domains
    assert yaml.safe_load(open("config/sources.yaml", encoding="utf-8"))["sources"] == []


def test_table_rows_stay_whole_and_navigation_is_dropped():
    rows = "\n".join(
        f"Scheme {i} | Exit load 1% if redeemed within 12 months | Direct plan | Growth option" for i in range(6)
    )
    chunks = split_text("## Exit load\n" + rows + "\nHome | About | Funds | Login | Help | Contact")
    assert all("Home | About" not in c for c in chunks)
    for c in chunks:
        for line in c.splitlines():
            assert line.count(" | ") == 3 or line.startswith("##")  # no row was cut in half


def test_chunk_ids_are_content_hashed_and_stable():
    text = "Exit load is a fee charged when units are redeemed early. " * 4
    a = chunk_document("src", "Exit Load", text)
    b = chunk_document("src", "Exit Load", text)
    c = chunk_document("src", "Exit Load", text + " Changed.")
    assert [x.id for x in a] == [x.id for x in b]
    assert a[0].id != c[0].id and a[0].id.startswith("src:exit-load:0:")
    assert chunk_id("s", "A b/c", 2, "x").startswith("s:a-b-c:2:")


def test_very_long_line_is_hard_split_below_the_limit():
    out = split_text(("Sentence about mutual funds. " * 200).strip())
    assert len(out) > 1 and max(map(len, out)) <= 1400
