"""The not-covered reply lists document titles; titles must not add sentences (found live: 4 of 3 sentences)."""

from datetime import date

from app.scope.templates import clean_title, render_template
from app.scope.validators import count_sentences

SIP_TITLES = [
    "How can i Stop my SIP in Mutual Fund? Easy 5 steps",
    "How to Start SIP Investment & Manage Missed Instalments",
    "What Happens If SIP Installment Fails? Reasons, Charges & Fix",
]


def test_titles_with_question_marks_do_not_add_sentences():
    body = render_template("FALLBACK_NOT_COVERED", date(2026, 12, 20), docs=SIP_TITLES).body
    assert count_sentences(body) <= 3
    assert "Easy 5 steps" in body  # the words survive, only the stops go


def test_junk_prefixes_stops_and_long_titles_are_cleaned():
    assert (
        clean_title(":: Topic of Interest | Apply in IPO through ASBA")
        == "Topic of Interest | Apply in IPO through ASBA"
    )
    assert clean_title("Is it safe? Yes!") == "Is it safe – Yes"
    assert clean_title("Mutual funds. Explained.") == "Mutual funds – Explained"
    long = clean_title("word " * 40)
    assert len(long) <= 70 and long == long.strip()
    assert (
        clean_title("How much does Groww charge for stocks? | Groww") == "How much does Groww charge for stocks | Groww"
    )


def test_duplicate_titles_are_listed_once_and_empty_input_names_the_corpus():
    body = render_template("FALLBACK_NOT_COVERED", date(2026, 12, 20), docs=["A guide", "A guide", "B guide"]).body
    assert body.count("A guide") == 1
    assert "the official corpus" in render_template("FALLBACK_NOT_COVERED", date(2026, 12, 20), docs=[]).body
