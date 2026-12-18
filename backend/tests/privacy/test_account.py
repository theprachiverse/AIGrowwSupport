import pytest

from .util import out


@pytest.mark.parametrize(
    "text",
    [
        "a/c no 123456",
        "folio 1234567",
        "account number 12345678",
        "acct 987654321",
        "IFSC SBIN0001234 branch 0001234",
        "123456789",
        "12345678901234567",
        "1234 5678 9012 3456",
        "1234-5678-9012-3456-789",
    ],
)
def test_account_like_numbers_are_redacted(text):
    result = out(text)
    assert "[REDACTED_ACCOUNT]" in result
    assert not any(ch.isdigit() for ch in result.replace("SBIN", ""))


def test_surrounding_words_survive():
    assert out("my folio 1234567 shows an exit load") == "my folio [REDACTED_ACCOUNT] shows an exit load"
