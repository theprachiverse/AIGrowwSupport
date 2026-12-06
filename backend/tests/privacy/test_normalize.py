"""Redaction replaces only the PII span; every other character stays exactly as written (GAP-03)."""

from app.privacy.normalize import normalize, normalize_with_map

from .util import FAKE_PAN, counts, out


def test_text_outside_the_span_is_byte_identical():
    original = f"\uff28\uff24\uff26\uff23 Mid Cap \u2014 PAN {FAKE_PAN}; ﬁnal \u00b2 answer"
    result = out(original)
    assert result == "\uff28\uff24\uff26\uff23 Mid Cap \u2014 PAN [REDACTED_PAN]; ﬁnal \u00b2 answer"


def test_number_words_that_are_not_pii_stay_as_words():
    text = "I tried one two three four times and it failed"
    assert counts(text) == {}
    assert out(text) == text  # not rewritten to "1234"


def test_text_without_pii_is_returned_unchanged():
    text = "Zero\u200bwidth \u0967\u0968 and café \u2014 fine"
    assert out(text) == text


def test_number_word_run_maps_back_to_the_original_words():
    r = out("my number is nine eight seven six five four three two one zero okay")
    assert r == "my number is [REDACTED_PHONE] okay"


def test_double_prefix_covers_its_own_word():
    r = out("call double nine eight seven six five four three two one now")
    assert r == "call [REDACTED_PHONE] now"


def test_normalize_helpers_agree():
    text = "\uff11\uff12\uff13 nine eight seven six"
    norm, spans = normalize_with_map(text)
    assert norm == normalize(text) == "123 9876"
    assert len(norm) == len(spans)
    assert spans[0] == (0, 1)


def test_invisible_characters_are_dropped_for_detection_only():
    norm, _ = normalize_with_map("9\u200b8\u200e7")
    assert norm == "987"
