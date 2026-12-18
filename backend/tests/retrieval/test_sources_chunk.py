"""Phase 3: allowlist rules (impl 7 tests) and chunking."""

import pytest
import yaml

from app.retrieval.chunk import chunk_document, chunk_id, is_heading, split_text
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


# --- headings travel with their text (the "NRI brokerage charges" bug) --------------------------------------------------
def test_a_heading_is_never_left_at_the_end_of_a_chunk():
    filler = "Standard accounts pay the lower of 20 rupees or one tenth of a percent of the order value. " * 9
    text = (
        filler
        + "\nNRI brokerage charges\nEquity brokerage: 0.10% with min 100 rupees per order. "
        + "More detail here. " * 10
    )
    chunks = split_text(text)
    assert len(chunks) >= 2
    for c in chunks[:-1]:
        assert not is_heading(c.splitlines()[-1]), f"chunk ends on a heading: {c.splitlines()[-1]!r}"
    owner = next(c for c in chunks if "0.10% with min 100" in c)
    assert "NRI brokerage charges" in owner  # the rate is never separated from the label that qualifies it


def test_lone_headings_are_not_emitted_and_are_kept_for_the_next_paragraph():
    body = "Demat and remat charges apply per certificate and courier costs are extra for physical documents. " * 2
    out = split_text("Other Charges\n" + body)
    assert len(out) == 1 and out[0].startswith("Other Charges\n")
    assert split_text("Other Charges") == []  # nothing to attach it to, and too short to stand alone


def test_heading_heuristic_does_not_swallow_data_lines():
    assert is_heading("NRI brokerage charges") and is_heading("## About Groww") and is_heading("Documents required:")
    assert not is_heading("Brokerage is 0.1% per order.")
    assert not is_heading("Retail $1,766.3 Institutional $704.0 Total $2,470.9")
    assert not is_heading("Scheme A | Exit load 1% | Direct")


def test_no_chunk_ever_exceeds_the_hard_limit_even_with_headings_in_play():
    from app.retrieval.chunk import MAX_CHARS

    menu = "\n".join(f"Top Gainers Stock {i}" for i in range(400))  # 400 label-like lines: not one heading
    long_line = "Brokerage is charged per executed order on the traded value. " * 40
    cases = [
        menu,
        f"NRI brokerage charges\n{long_line}",
        f"Heading one\nHeading two\nHeading three\n{long_line}\nOther Charges\n{long_line}",
        "\n".join(["Charges"] + [long_line] * 3 + ["More"]),
        "x" * 5000,  # no space or sentence boundary at all
    ]
    for text in cases:
        out = split_text(text)
        assert out, text[:30]
        assert max(map(len, out)) <= MAX_CHARS, (text[:30], max(map(len, out)))


def test_only_a_couple_of_short_heading_lines_travel_to_the_next_chunk():
    intro = "Standard accounts pay the lower of 20 rupees or one tenth of a percent of the order value. " * 5
    labels = "\n".join(f"Label number {i}" for i in range(6))
    big = "Delivery trades and intraday trades are charged on the executed value of each order. " * 9
    chunks = split_text(f"{intro}\n{labels}\n{big}")
    assert len(chunks) == 2
    assert chunks[0].endswith("Label number 3")  # the first four labels stay put
    assert chunks[1].startswith(
        "Label number 4\nLabel number 5\n"
    )  # only the last two travel, with the text they lead into
