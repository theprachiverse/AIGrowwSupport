import pytest

from .util import counts, make_aadhaar, out

A = make_aadhaar()  # Verhoeff-valid


def _grouped(v: str, sep: str) -> str:
    return sep.join(v[i : i + 4] for i in range(0, len(v), 4))


def test_plain_valid_aadhaar():
    assert out(f"aadhaar {A}") == "aadhaar [REDACTED_AADHAAR]"
    assert counts(f"my uid is {A}") == {"AADHAAR": 1}


@pytest.mark.parametrize("sep", [" ", "-", "/", ".", "_", "  ", " - "])
def test_grouped_aadhaar(sep):
    result = out(f"id {_grouped(A, sep)} ok")
    assert "[REDACTED_" in result
    assert A[:4] not in result and A[4:8] not in result


def test_aadhaar_that_fails_the_checksum_is_still_redacted():
    # arch §5.2: bias toward over-redaction. It is typed ACCOUNT, but nothing leaks.
    bad = "234567890123"
    assert "[REDACTED_" in out(f"number {bad}")
    assert bad not in out(f"number {bad}")


def test_devanagari_and_fullwidth_digits():
    dev = A.translate(str.maketrans("0123456789", "\u0966\u0967\u0968\u0969\u096a\u096b\u096c\u096d\u096e\u096f"))
    full = A.translate(str.maketrans("0123456789", "".join(chr(0xFF10 + i) for i in range(10))))
    assert "[REDACTED_AADHAAR]" in out(f"aadhaar {dev}")
    assert "[REDACTED_AADHAAR]" in out(f"aadhaar {full}")


WORDS = {
    "0": "zero",
    "1": "one",
    "2": "two",
    "3": "three",
    "4": "four",
    "5": "five",
    "6": "six",
    "7": "seven",
    "8": "eight",
    "9": "nine",
}
HINDI = {
    "0": "shunya",
    "1": "ek",
    "2": "do",
    "3": "teen",
    "4": "char",
    "5": "paanch",
    "6": "chhe",
    "7": "saat",
    "8": "aath",
    "9": "nau",
}


def test_english_number_words():
    spoken = " ".join(WORDS[c] for c in A)
    result = out(f"my aadhaar is {spoken}")
    assert result.startswith("my aadhaar is [REDACTED_")
    assert "two three" not in result


def test_hinglish_number_words():
    spoken = " ".join(HINDI[c] for c in A)
    assert "[REDACTED_" in out(f"mera aadhaar {spoken} hai")


def test_double_and_triple_number_words():
    r = out("call double nine eight seven six five four three two one")
    assert "[REDACTED_PHONE]" in r


def test_plus91_prefix_is_not_taken_for_an_aadhaar():
    r = counts("+91 98765 43210")
    assert "AADHAAR" not in r and r.get("PHONE") == 1
