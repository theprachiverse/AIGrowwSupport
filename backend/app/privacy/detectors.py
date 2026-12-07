"""PII detection over NORMALIZED text (see normalize.py; arch §5.2).

Rather than one regex per PII type, find every digit run (digits with limited separators between
them) and classify it by length and nearby words. The bias is toward over-redaction.

Differences from the first sketch in impl §5, each closing an edge case from Docs/edgeCase.md:
  * digit runs accept `/ , _` and up to two spaces as separators, not one of ` - .` only (PII-05)
  * a PAN glued to letters is caught by a compact pattern with no leading boundary       (PII-02)
  * a bare 6-digit run after "scheme code" / "AMFI code" is not an OTP                   (PII-14)
  * dates, month/year and comma-grouped amounts are skipped as non-PII                   (PII-13)
"""

import re
from dataclasses import dataclass

from .verhoeff import verhoeff_valid

# --- patterns -----------------------------------------------------------------------------------
_B = r"(?<![A-Za-z0-9])"
_E = r"(?![A-Za-z0-9])"
_PAN_SEP = r"[\s\-./_]{1,3}"
_PAN_SEP_OPT = r"[\s\-./_]{0,3}"
# A PAN is 5 letters, 4 digits, 1 letter. Separators must be consistent, so ordinary prose such as
# "in the 1960s" or "early-2000s" (letters and digits split differently) does not match.
PAN_PATTERNS = [
    # ABCDE1234F, glued to preceding letters too ("myPANABCDE1234F")
    re.compile(rf"[A-Za-z]{{5}}\d{{4}}[A-Za-z]{_E}"),
    # ABCDE 1234 F / ABCDE-1234-F: the same separator on both sides of the digits
    re.compile(rf"{_B}[A-Za-z]{{5}}({_PAN_SEP})\d{{4}}\1[A-Za-z]{_E}"),
    # A-B-C-D-E-1-2-3-4-F: one separator between every character
    re.compile(
        rf"{_B}[A-Za-z]([\s\-./_])[A-Za-z]\1[A-Za-z]\1[A-Za-z]\1[A-Za-z]\1\d\1\d\1\d\1\d\1[A-Za-z]{_E}"
    ),
    # All upper case (how a PAN is written; ordinary prose is not): any separators, even mixed,
    # e.g. "ABCDE 1234F", "ABCDE1234 F", "ABCDE 1234-F"
    re.compile(rf"{_B}[A-Z]{{5}}{_PAN_SEP_OPT}\d{{4}}{_PAN_SEP_OPT}[A-Z]{_E}"),
    # All upper case, regrouped anywhere ("LHLT F185 0Y", the way a long ID is copied in fours): at most one separator
    # between any two characters of the 5 letters + 4 digits + 1 letter shape
    re.compile(rf"{_B}[A-Z](?:[\s\-./_]?[A-Z]){{4}}[\s\-./_]?\d(?:[\s\-./_]?\d){{3}}[\s\-./_]?[A-Z]{_E}"),
]

# digits joined by: 1-2 spaces, a dash with optional spaces around it, or one of . / _ , with NO
# spaces (a "." or "," followed by a space is a sentence or list break, e.g. "in 2015. 11. The")
_DIGIT_SEP = r"(?:\s{1,2}|\s?[\-–]\s?|[./_,])"
DIGIT_RUN_RE = re.compile(rf"(?<!\d)\d(?:{_DIGIT_SEP}?\d)+(?!\d)")

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
UPI_RE = re.compile(r"\b[\w.\-]{2,}@(?:ok\w+|ybl|paytm|upi|ibl|axl|apl)\b", re.I)

# runs that are not PII
DATE_RE = re.compile(r"^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$")
ISO_DATE_RE = re.compile(r"^\d{4}[./-]\d{1,2}[./-]\d{1,2}$")
MONTH_YEAR_RE = re.compile(r"^\d{1,2}[/-]\d{4}$")
YEAR_RANGE_RE = re.compile(r"^(19|20)\d{2}[/-](\d{2}|(19|20)\d{2})$")  # FY 2025-26, 2025/26
DECIMAL_RE = re.compile(r"^\d+\.\d{1,4}$")
AMOUNT_WESTERN_RE = re.compile(r"^\d{1,3}(,\d{3})+$")
AMOUNT_INDIAN_RE = re.compile(r"^\d{1,2}(,\d{2})*,\d{3}$")

KW_AADHAAR = re.compile(r"aadh?aa?r|\buid\b", re.I)
KW_ACCOUNT = re.compile(r"account|\ba/?c\b|acct|folio|ifsc|bank", re.I)
KW_OTP_STRONG = re.compile(r"\botp\b|\bpin\b|verification|one[\s-]?time|passcode", re.I)
KW_OTP_CODE = re.compile(r"\bcode\b", re.I)  # weak: "Bankruptcy Code, 2016", "scheme code"
YEAR_RE = re.compile(r"^(19|20)\d{2}$")
YEAR_THEN_NUMBER_RE = re.compile(r"^(19|20)\d{2}\s\d{1,2}$")  # "June 19, 2014 11 SEBI circular"
KW_PHONE = re.compile(r"phone|mobile|whatsapp|\bcall(?:s|ed|ing)?\b|contact|\bph\b", re.I)
UNIT_NEAR = re.compile(
    r"(₹|\brs\.?|\binr\b|rupees?|lakh|crore|days?|months?|years?|%|units?|\bsip\b|nav)", re.I
)
# "scheme code 118989", "AMFI code: 118989": a public identifier, not an OTP
SCHEME_CODE_BEFORE = re.compile(
    r"(?:scheme|amfi|fund|isin)\s*(?:code|id|no\.?|number)\s*(?:is|of|:|=|-)?\s*$", re.I
)


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    kind: str      # PAN | AADHAAR | PHONE | ACCOUNT | OTP | EMAIL | UPI
    priority: int  # higher wins on overlap


def _window(text: str, start: int, end: int, n: int = 40) -> str:
    return text[max(0, start - n): end + n]


def _plausible_date(raw: str) -> bool:
    """A date shape with in-range day and month. "48-29-13" has the shape but is not a date."""
    parts = [int(p) for p in re.split(r"[./-]", raw)]
    if ISO_DATE_RE.match(raw):
        return (parts[1] <= 12 and 1 <= parts[2] <= 31) or (parts[2] <= 12 and 1 <= parts[1] <= 31)
    a, b = parts[0], parts[1]
    return (1 <= a <= 31 and 1 <= b <= 12) or (1 <= a <= 12 and 1 <= b <= 31)


def _is_non_pii_run(raw: str) -> bool:
    if (DATE_RE.match(raw) or ISO_DATE_RE.match(raw)) and _plausible_date(raw):
        return True
    pieces = raw.split()
    if len(pieces) > 1 and any(
        DECIMAL_RE.match(p) or AMOUNT_WESTERN_RE.match(p) or AMOUNT_INDIAN_RE.match(p)
        for p in pieces
    ):
        return True  # a formatted figure inside the chain: prose or a table row, not an identifier
    return bool(
        MONTH_YEAR_RE.match(raw) or YEAR_RANGE_RE.match(raw) or DECIMAL_RE.match(raw)
        or AMOUNT_WESTERN_RE.match(raw) or AMOUNT_INDIAN_RE.match(raw)
    )


def _classify_digit_run(text: str, m: re.Match[str], *, strict_otp: bool) -> Span | None:
    raw = m.group(0)
    if _is_non_pii_run(raw):
        return None
    digits = "".join(c for c in raw if c.isdigit())
    n = len(digits)
    ctx = _window(text, m.start(), m.end())
    plus91 = text[max(0, m.start() - 1): m.start()] == "+"
    start, end = m.start(), m.end()

    if n == 12 and (verhoeff_valid(digits) or KW_AADHAAR.search(ctx)) and not plus91:
        return Span(start, end, "AADHAAR", 50)
    indian_mobile = n == 10 and digits[0] in "6789"
    indian_mobile_with_91 = n == 12 and digits.startswith("91") and digits[2] in "6789"
    if indian_mobile or indian_mobile_with_91:
        return Span(start, end, "PHONE", 40)
    if n >= 9:
        return Span(start, end, "ACCOUNT", 30)
    if n >= 6 and KW_ACCOUNT.search(ctx):
        return Span(start, end, "ACCOUNT", 30)
    # Below here only the weak, keyword-driven rules remain. A dotted run ("10.1.4", "2.12.6") is a
    # section number or version, never an OTP or a partial phone number.
    if "." in raw or YEAR_THEN_NUMBER_RE.match(raw):
        return None
    if 4 <= n <= 8 and SCHEME_CODE_BEFORE.search(text[max(0, start - 30): start]):
        return None
    year_like = bool(YEAR_RE.match(digits))  # a lone 4-digit year is not an OTP or a phone part
    if 4 <= n <= 8 and KW_OTP_STRONG.search(ctx):
        return Span(start, end, "OTP", 20)
    if 4 <= n <= 8 and not year_like and KW_OTP_CODE.search(ctx):
        return Span(start, end, "OTP", 20)
    # A bare 6-digit number not next to a unit or currency is treated as an OTP (over-redaction).
    if strict_otp and n == 6 and not UNIT_NEAR.search(_window(text, start, end, 12)):
        return Span(start, end, "OTP", 20)
    if 4 <= n <= 8 and not year_like and KW_PHONE.search(ctx):
        return Span(start, end, "PHONE", 40)
    return None


def find_pii(text: str, *, strict_otp: bool = True) -> list[Span]:
    """Find PII spans in already-normalized `text`, resolved so no two spans overlap."""
    spans = [
        Span(m.start(), m.end(), "PAN", 60) for rx in PAN_PATTERNS for m in rx.finditer(text)
    ]
    spans += [Span(m.start(), m.end(), "EMAIL", 10) for m in EMAIL_RE.finditer(text)]
    spans += [Span(m.start(), m.end(), "UPI", 10) for m in UPI_RE.finditer(text)]
    for m in DIGIT_RUN_RE.finditer(text):
        if s := _classify_digit_run(text, m, strict_otp=strict_otp):
            spans.append(s)
    return _resolve_overlaps(spans)


def _resolve_overlaps(spans: list[Span]) -> list[Span]:
    chosen: list[Span] = []
    for s in sorted(spans, key=lambda s: (-s.priority, -(s.end - s.start))):
        if all(s.end <= c.start or s.start >= c.end for c in chosen):
            chosen.append(s)
    return sorted(chosen, key=lambda s: s.start)
