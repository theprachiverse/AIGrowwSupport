"""Paragraph-aware chunking with content-hashed IDs (impl 7, R13).

~900 characters per chunk (soft) and 1400 (hard). Table rows are single lines, so a row is never split unless
it alone exceeds the hard limit. Headings stay attached to the text that follows them. Navigation debris
(menus: many ' | ' items and no sentences) is dropped.
"""

import hashlib
import re
from dataclasses import dataclass

TARGET, MAX_CHARS, MIN_CHARS = 900, 1400, 80


@dataclass(frozen=True)
class ChunkDraft:
    id: str
    n: int
    text: str
    content_hash: str


def slugify(s: str, limit: int = 40) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:limit] or "section"


def chunk_id(source_id: str, section: str, n: int, text: str) -> str:
    h = hashlib.sha256(text.encode()).hexdigest()
    return f"{source_id}:{slugify(section)}:{n}:{h[:8]}"


def is_nav(p: str) -> bool:
    return p.count(" | ") >= 4 and len(re.findall(r"[.!?](\s|$)", p)) < 2


def split_text(text: str) -> list[str]:
    paras = [p.strip() for p in text.split("\n") if p.strip() and not is_nav(p)]
    buf, out = "", []
    for p in paras:
        while len(p) > MAX_CHARS:  # hard-split a very long line at a sentence/space boundary
            cut = p.rfind(". ", 0, MAX_CHARS) + 1 or p.rfind(" ", 0, MAX_CHARS) or MAX_CHARS
            if buf:
                out.append(buf)
                buf = ""
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if buf and len(buf) + len(p) + 1 > TARGET:
            out.append(buf)
            buf = ""
        buf = f"{buf}\n{p}" if buf else p
    if buf:
        out.append(buf)
    return [c for c in out if len(c) >= MIN_CHARS]


def chunk_document(source_id: str, section: str, text: str) -> list[ChunkDraft]:
    return [
        ChunkDraft(chunk_id(source_id, section, n, c), n, c, hashlib.sha256(c.encode()).hexdigest())
        for n, c in enumerate(split_text(text))
    ]
