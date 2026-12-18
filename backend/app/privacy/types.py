"""The Privacy Firewall's types and entry points (arch §5.4).

`RedactedText` marks text that has passed the firewall. It can only be created by `redact()`
or `assert_clean()`; downstream code (DB columns, agent state, LLM prompts) requires it.
"""

from collections import Counter
from dataclasses import dataclass

from .detectors import find_pii
from .normalize import mask_chunk_ids, normalize, normalize_with_map


class PIILeakError(ValueError):
    """Raised when text that must be clean contains PII. The message never includes the text."""


class RedactedText(str):
    """Text proven PII-free. Create only via redact() or assert_clean().

    Any str operation (slicing, +, format) returns a plain str, so derived text
    must pass through the firewall again before it can be stored.
    """

    __slots__ = ()

    def __new__(cls, *_args: object, **_kwargs: object) -> "RedactedText":
        # blocks RedactedText("...")
        raise TypeError("Use privacy.redact() or privacy.assert_clean()")

    def __reduce__(self) -> tuple[object, ...]:
        # copy/pickle would otherwise call the blocked __new__
        return (_trust, (str.__str__(self),))


def _trust(value: str) -> RedactedText:
    return str.__new__(RedactedText, value)


@dataclass(frozen=True)
class RedactionResult:
    text: RedactedText
    counts: dict[str, int]  # {"PAN": 1, "OTP": 2}; never values, offsets or hashes

    @property
    def had_pii(self) -> bool:
        return bool(self.counts)


def redact(raw: str) -> RedactionResult:
    """Replace every detected PII span with `[REDACTED_<TYPE>]`.

    Detection runs on a normalized copy; the replacement is applied to the ORIGINAL text, so
    everything outside the PII spans is returned exactly as it was written.
    """
    found = find_pii(normalize(raw))
    if not found:
        return RedactionResult(_trust(raw), {})

    # Same normalization again, this time keeping the map back to the original characters.
    _norm, spans_map = normalize_with_map(raw)
    out: list[str] = []
    counts: Counter[str] = Counter()
    last = 0
    for s in found:
        start = max(spans_map[s.start][0], last)
        end = max(spans_map[s.end - 1][1], start)
        out += [raw[last:start], f"[REDACTED_{s.kind}]"]
        last = end
        counts[s.kind] += 1
    out.append(raw[last:])
    return RedactionResult(_trust("".join(out)), dict(counts))


def contains_pii(text: str) -> bool:
    return bool(find_pii(normalize(text)))


def assert_clean(text: str, *, what: str = "text", allow_chunk_ids: bool = False) -> RedactedText:
    """For model outputs and human edits: verify, never rewrite. `allow_chunk_ids` is for our own agent output, which
    carries internal chunk ids (see normalize.mask_chunk_ids); human-written text never gets it."""
    found = find_pii(normalize(mask_chunk_ids(text) if allow_chunk_ids else text))
    if found:
        kinds = sorted({s.kind for s in found})
        raise PIILeakError(f"{what} contains PII of types {kinds}")
    return _trust(text)
