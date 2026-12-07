"""Validator catalogue (arch 10.3) as pure functions: sentence/URL counts, banned phrases, grounding, footer."""

import re
from collections.abc import Callable, Iterable
from functools import lru_cache

import pysbd

from .policy import Policy, get_policy

URL_RE = re.compile(r"(https?://|www\.)\S+|\b[\w-]+\.(com|in|org|net|gov|co)\b/?\S*", re.I)
NUM_RE = re.compile(r"\d+(?:[.,]\d+)*\s?%?")
FOOTER_RE = re.compile(r"^Last updated: \d{2} \w{3} \d{4}")


@lru_cache(maxsize=1)
def _segmenter() -> pysbd.Segmenter:
    return pysbd.Segmenter(language="en", clean=False)  # handles "Rs.", "e.g." and decimals


def count_sentences(text: str) -> int:
    return len([s for s in _segmenter().segment(text) if s.strip()])


def count_urls(text: str) -> int:
    return len(URL_RE.findall(text))


def output_banned(text: str, policy: Policy | None = None) -> list[str]:
    """Pattern ids of banned phrases found (ids only, never the phrase)."""
    pol = policy or get_policy()
    return [f"output_banned[{i}]" for i, rx in enumerate(pol.output_banned) if rx.search(text)]


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s).replace(",", "")


def numbers_grounded(sentences: Iterable[str], chunk_texts: Iterable[str]) -> list[str]:
    """Numbers in the answer that do not appear verbatim in the cited chunk texts."""
    haystack = _squash(" ".join(chunk_texts))
    missing = []
    for s in sentences:
        for n in NUM_RE.findall(s):
            if _squash(n).rstrip(".") not in haystack:
                missing.append(n)
    return missing


def single_source(chunk_ids: Iterable[str | None], chunk_source: Callable[[str], str]) -> bool:
    return len({chunk_source(i) for i in chunk_ids if i}) <= 1


def footer_ok(footer: str) -> bool:
    return bool(FOOTER_RE.match(footer))
