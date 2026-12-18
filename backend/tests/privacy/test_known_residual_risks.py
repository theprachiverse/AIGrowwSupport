"""Documented residual risks (Docs/edgeCase.md). Each test states what is NOT yet caught.

`xfail(strict=True)`: if the detector is ever improved so one of these passes, the test fails
loudly and the xfail mark (and the edgeCase.md row) should be removed.
"""

import pytest

from .util import out


@pytest.mark.xfail(strict=True, reason="PII-07: number words in groups of fewer than 4 with filler between them")
def test_number_words_in_short_groups_with_filler():
    text = "nine eight seven, that is my number, six five four three two one zero"
    assert "987" not in out(text) and "[REDACTED_" in out(text)


def test_pii_split_across_two_separate_messages_is_not_joined():
    """PII-21: each message is safe alone and messages are never concatenated. Accepted risk."""
    assert "[REDACTED_" not in out("my number is 98765")
    assert "[REDACTED_" not in out("43210 is the rest")


@pytest.mark.xfail(
    strict=True,
    reason="PII-22: an OTP starting 19xx/20xx written 4+2 ('1988 26') matches the year-then-number exemption",
)
def test_otp_written_four_plus_two_starting_with_a_year():
    assert "[REDACTED_" in out("Repeat: 1988 26.")
