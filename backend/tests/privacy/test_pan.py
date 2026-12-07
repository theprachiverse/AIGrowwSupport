import pytest

from .util import FAKE_PAN, counts, out


def test_plain_pan_and_surrounding_text_is_untouched():
    assert out(f"My PAN is {FAKE_PAN}, what is the exit load?") == (
        "My PAN is [REDACTED_PAN], what is the exit load?"
    )
    assert counts(f"PAN {FAKE_PAN}") == {"PAN": 1}


@pytest.mark.parametrize(
    "form",
    [
        "abcde1234f",                       # lower case
        "ABCDE 1234 F",                     # spaced
        "A-B-C-D-E-1-2-3-4-F",              # dashed every char
        "ABCDE - 1234 - F",                 # space, dash, space
        "ABCDE_1234_F",                     # underscores
        "ABCDE/1234/F",                     # slashes
        "ABCDE  1234  F",                   # double spaces
        "\uff21\uff22\uff23\uff24\uff25\uff11\uff12\uff13\uff14\uff26",  # full-width
        "ABC\u200bDE1234F",                 # zero-width space inside
        "\u0410BCD\u04151234F",             # Cyrillic А and Е standing in for A and E
        "\u0391BCDE1234F",                  # Greek capital alpha
    ],
)
def test_pan_forms_are_redacted(form):
    result = out(f"my pan is {form} thanks")
    assert "[REDACTED_PAN]" in result
    assert result == "my pan is [REDACTED_PAN] thanks"


def test_pan_glued_to_letters():
    assert "[REDACTED_PAN]" in out(f"myPAN{FAKE_PAN}")


def test_pan_split_across_a_sentence_break():
    assert "[REDACTED_PAN]" in out("My PAN is ABCDE. 1234F")


def test_two_pans_in_one_message():
    r = out(f"{FAKE_PAN} and also FGHIJ5678K")
    assert r == "[REDACTED_PAN] and also [REDACTED_PAN]"
    assert counts(f"{FAKE_PAN} and also FGHIJ5678K") == {"PAN": 2}


def test_pan_mid_sentence_followed_by_punctuation():
    assert out(f"is ({FAKE_PAN}) valid?") == "is ([REDACTED_PAN]) valid?"


@pytest.mark.parametrize("form", ["LHLT F185 0Y", "LHLTF 185 0Y", "L-H-L-T F1850 Y", "LHLT\u00a0F185\u00a00Y"])
def test_pan_regrouped_in_fours_is_redacted(form):
    assert out(f"my pan is {form} thanks") == "my pan is [REDACTED_PAN] thanks"


def test_all_caps_headings_with_numbers_are_not_a_regrouped_pan():
    for text in ("NIFTY FUND 1234 A", "SEBI CIRCULAR 2024 NOTE", "THE ELSS 3 YEAR LOCK IN"):
        assert "[REDACTED_" not in out(text)
