"""Helpers shared by the privacy tests. All values are synthetic."""

from app.privacy import redact
from app.privacy.verhoeff import verhoeff_check_digit


def out(text: str) -> str:
    return str(redact(text).text)


def counts(text: str) -> dict[str, int]:
    return redact(text).counts


def make_aadhaar(first_eleven: str = "23456789012") -> str:
    """A Verhoeff-valid, obviously fake 12-digit number."""
    return first_eleven + verhoeff_check_digit(first_eleven)


FAKE_PAN = "ABCDE1234F"
