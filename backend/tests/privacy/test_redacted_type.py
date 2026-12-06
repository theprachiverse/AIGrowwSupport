import copy
import pickle

import pytest

from app.privacy import PIILeakError, RedactedText, assert_clean, redact

from .util import FAKE_PAN


def test_cannot_construct_directly():
    with pytest.raises(TypeError):
        RedactedText("hello")


def test_redact_returns_redacted_text():
    assert isinstance(redact("hello").text, RedactedText)
    assert isinstance(redact(f"pan {FAKE_PAN}").text, RedactedText)


def test_string_operations_return_plain_str():
    t = redact("hello world").text
    assert type(t + "!") is str
    assert type(t[:5]) is str
    assert type(f"{t}") is str
    assert type(t.upper()) is str


def test_copy_and_pickle_keep_the_type():
    t = redact("hello world").text
    assert type(copy.copy(t)) is RedactedText
    assert type(copy.deepcopy(t)) is RedactedText
    assert type(pickle.loads(pickle.dumps(t))) is RedactedText


def test_assert_clean_accepts_clean_text_without_rewriting():
    t = assert_clean("What is the exit load of HDFC Mid Cap Fund?")
    assert isinstance(t, RedactedText)
    assert t == "What is the exit load of HDFC Mid Cap Fund?"


def test_assert_clean_rejects_pii_without_echoing_it():
    with pytest.raises(PIILeakError) as exc:
        assert_clean(f"my pan is {FAKE_PAN}", what="edited draft")
    assert FAKE_PAN not in str(exc.value)
    assert "PAN" in str(exc.value) and "edited draft" in str(exc.value)


def test_counts_hold_types_never_values():
    r = redact(f"{FAKE_PAN} otp 482913")
    assert r.counts == {"PAN": 1, "OTP": 1}
    assert r.had_pii
    assert FAKE_PAN not in repr(r.counts)
