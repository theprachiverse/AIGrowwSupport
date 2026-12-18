"""Normalization for PII *detection* (arch §5.2).

The normalized string is only used to find PII. `normalize_with_map` also returns, for each
normalized character, the span of the ORIGINAL text it came from, so a detected span can be
replaced in the original text and everything around it stays byte-for-byte untouched. That keeps
stored text (and verbatim review quotes) identical to the source apart from the redacted spans.

What gets normalized:
  * invisible characters (zero-width, bidi controls, soft hyphen) are dropped
  * any Unicode decimal digit (Devanagari, Arabic-Indic, full-width, ...) becomes ASCII 0-9
  * NFKC folds look-alike forms (full-width letters, ligatures, superscripts)
  * Cyrillic/Greek letters that look like Latin letters map to the Latin letter
  * runs of 4+ number words ("nine eight seven six", "ek do teen char", "double nine") become digits
"""

import re
import unicodedata

Span = tuple[int, int]  # (start, end) offsets into the original text

_INVISIBLE = frozenset(
    "​‌‍⁠﻿­᠎"  # zero-width, word joiner, BOM, soft hyphen
    "‎‏‪‫‬‭‮⁦⁧⁨⁩"  # bidi controls
)

# Latin look-alikes used to dodge a PAN regex. Applied for detection only.
_CONFUSABLE_MAP = {
    # Cyrillic
    "А": "A",
    "В": "B",
    "С": "C",
    "Е": "E",
    "Н": "H",
    "І": "I",
    "Ј": "J",
    "К": "K",
    "М": "M",
    "О": "O",
    "Р": "P",
    "Ѕ": "S",
    "Т": "T",
    "Х": "X",
    "а": "a",
    "с": "c",
    "е": "e",
    "о": "o",
    "р": "p",
    "х": "x",
    "у": "y",
    "і": "i",
    "ѕ": "s",
    "ј": "j",
    # Greek
    "Α": "A",
    "Β": "B",
    "Ε": "E",
    "Ζ": "Z",
    "Η": "H",
    "Ι": "I",
    "Κ": "K",
    "Μ": "M",
    "Ν": "N",
    "Ο": "O",
    "Ρ": "P",
    "Τ": "T",
    "Υ": "Y",
    "Χ": "X",
    "ο": "o",
    "ν": "v",
}

_CONFUSABLES = str.maketrans(_CONFUSABLE_MAP)

NUMBER_WORDS = {
    # English
    "zero": "0",
    "oh": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
    # Hindi / Hinglish
    "shunya": "0",
    "ek": "1",
    "do": "2",
    "teen": "3",
    "char": "4",
    "chaar": "4",
    "paanch": "5",
    "panch": "5",
    "chhe": "6",
    "che": "6",
    "saat": "7",
    "aath": "8",
    "nau": "9",
}
_W = "(?:" + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True)) + ")"
_TOKEN = rf"(?:(?:double|triple)\s+)?{_W}"
# Only runs of >= 4 number words are converted, so "one year" or "do you" stay untouched.
_RUN = re.compile(rf"\b{_TOKEN}(?:[\s,\-]+{_TOKEN}){{3,}}\b", re.IGNORECASE)
_WORD = re.compile(r"[A-Za-z]+")


def _norm_char(c: str) -> str:
    if c in _INVISIBLE:
        return ""
    if c.isascii():
        return c
    if c.isdecimal():
        return str(unicodedata.decimal(c))
    return unicodedata.normalize("NFKC", c).translate(_CONFUSABLES)


def _run_tokens(run: str) -> list[tuple[str, int, int]]:
    """For one number-word run: (digits, start, end) of each word group, offsets within `run`."""
    out: list[tuple[str, int, int]] = []
    repeat, prefix_start = 1, 0
    for m in _WORD.finditer(run):
        tok = m.group(0).lower()
        if tok in ("double", "triple"):
            repeat, prefix_start = (2 if tok == "double" else 3), m.start()
            continue
        first = prefix_start if repeat > 1 else m.start()
        out.append((NUMBER_WORDS[tok] * repeat, first, m.end()))
        repeat = 1
    return out


def _run_digits(run: str, base: int, spans: list[Span]) -> list[tuple[str, Span]]:
    """Digits for one number-word run, each paired with the original span of its word(s)."""
    out: list[tuple[str, Span]] = []
    for digits, first, last in _run_tokens(run):
        span = (spans[base + first][0], spans[base + last - 1][1])
        out.extend((d, span) for d in digits)
    return out


def normalize_with_map(text: str) -> tuple[str, list[Span]]:
    """Return (normalized text, original span for every normalized character)."""
    chars: list[str] = []
    spans: list[Span] = []
    for i, c in enumerate(text):
        for ch in _norm_char(c):
            chars.append(ch)
            spans.append((i, i + 1))
    s = "".join(chars)

    out_chars: list[str] = []
    out_spans: list[Span] = []
    last = 0
    for m in _RUN.finditer(s):
        out_chars.extend(s[last : m.start()])
        out_spans.extend(spans[last : m.start()])
        for d, sp in _run_digits(m.group(0), m.start(), spans):
            out_chars.append(d)
            out_spans.append(sp)
        last = m.end()
    out_chars.extend(s[last:])
    out_spans.extend(spans[last:])
    return "".join(out_chars), out_spans


def normalize(text: str) -> str:
    """Normalized text only (no offset map). Fast path for plain ASCII."""
    s = text if text.isascii() else "".join(map(_norm_char, text))
    return _RUN.sub(lambda m: "".join(d for d, _, _ in _run_tokens(m.group(0))), s)


# Chunk ids are minted by our own indexer (`retrieval.chunk.chunk_id`: source:slug:n:8-hex-of-sha256). They are public
# identifiers, but their hash and slug look like OTPs and account numbers ("...:2:6e978245", "how-to-open-sip-account"),
# which made the outbound guard withhold about a quarter of real answers. Verification scans of OUR OWN prompts, model
# output and trace JSON mask them first. Same length, letters only, so offsets and neighbouring text are unchanged.
# Never applied at intake: `redact()` still sees every character a user typed.
_CHUNK_ID = re.compile(r"(?<![A-Za-z0-9])[a-z][a-z0-9_-]*:[a-z0-9-]+:\d{1,5}:[0-9a-f]{8}(?![A-Za-z0-9])")


# Source ids are "src-" + 10 hex of sha256(url) (retrieval.persist.source_id); stored beside chunk ids in bullets/traces.
_SOURCE_ID = re.compile(r"(?<![A-Za-z0-9])src-[0-9a-f]{10}(?![A-Za-z0-9])")


# Official source links carry long digit runs in their paths ("...-fund94990070413c49458741c064b26bca8a.pdf"). The path
# of a URL is masked; the query string and fragment are NOT, because those are where personal data travels.
_URL_PATH = re.compile(r"https?://[^\s\"'<>?#]+")


# Row labels our own prompt builders put in front of each review or quote candidate: "[8063] text". Only a label at the
# start of a line (a real newline, or the two characters \n inside json.dumps output) is masked.
_ROW_LABEL = re.compile(r"(?:^|(?<=\n)|(?<=\\n)|(?<=\"))\[\d{1,9}\](?= )")


def mask_chunk_ids(text: str) -> str:
    """Mask internal ids and URL paths (same length, letters only) for verification scans of our own data."""
    for rx in (_CHUNK_ID, _SOURCE_ID, _URL_PATH, _ROW_LABEL):
        text = rx.sub(lambda m: "x" * len(m.group(0)), text)
    return text
