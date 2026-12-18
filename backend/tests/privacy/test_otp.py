import pytest

from .util import counts, out


@pytest.mark.parametrize(
    "text",
    [
        "OTP is 482913",
        "my otp 4 8 2 9 1 3",
        "code: 4829",
        "verification code 482913",
        "482913",
        "otp 482913 came but I want the expense ratio",
        "pin 4829",
        "OTP 48-29-13",
        "OTP 4829,13",
    ],
)
def test_otp_forms(text):
    result = out(text)
    assert "[REDACTED_OTP]" in result
    assert "4829" not in result and "4 8 2 9" not in result


def test_dash_separated_otp_is_not_mistaken_for_a_date():
    assert "[REDACTED_OTP]" in out("OTP 48-29-13")
    assert out("as of 31-03-2026") == "as of 31-03-2026"  # a real date still survives


def test_bare_six_digits_next_to_a_unit_word_is_not_an_otp():
    """Designed trade-off (impl §5): keeps "NAV of 118989" answerable. A real OTP is normally
    accompanied by an OTP/code/pin word, which is always redacted."""
    assert out("NAV of 118989") == "NAV of 118989"
    assert "[REDACTED_OTP]" in out("otp 118989 nav of the fund")


def test_otp_counted_once():
    assert counts("OTP is 482913") == {"OTP": 1}
