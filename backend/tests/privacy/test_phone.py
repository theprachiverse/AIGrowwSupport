import pytest

from .util import counts, out


@pytest.mark.parametrize(
    "form",
    [
        "9876543210",
        "+91 98765 43210",
        "+91-9876543210",
        "098765 43210",
        "98765-43210",
        "98765,43210",
        "98765/43210",
        "98765  43210",
        "\u096f\u096e\u096d\u096c\u096b\u096a\u0969\u0968\u0967\u0966",
    ],
)
def test_phone_forms(form):
    result = out(f"call me on {form} please")
    assert "[REDACTED_" in result
    assert "98765" not in result and "43210" not in result


def test_ten_digit_number_not_starting_6_to_9_is_still_redacted():
    assert "[REDACTED_ACCOUNT]" in out("number 1234567890")


def test_phone_counts_as_phone():
    assert counts("9876543210") == {"PHONE": 1}
