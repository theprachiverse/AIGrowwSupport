"""Paragraph-aware chunking with content-hashed IDs (impl 7, R13).

~900 characters per chunk (soft) and 1400 (hard). Table rows are single lines, so a row is never split unless
it alone exceeds the hard limit. A heading is never left at the end of a chunk: it moves to the start of the next one (see `is_heading`). Navigation debris
(menus: many ' | ' items and no sentences) is dropped.
"""

import hashlib
import re
from dataclasses import dataclass

TARGET, MAX_CHARS, MIN_CHARS = 900, 1400, 80
MAX_CARRY_LINES, MAX_CARRY_CHARS = 2, 200  # a heading that travels with the next chunk: few lines, short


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


def is_heading(line: str) -> bool:
    """A short label line that introduces the text after it ("NRI brokerage charges", "## About", "Documents required:").
    Deliberately loose: wrongly treating a short line as a heading only moves it into the next chunk."""
    line = line.strip()
    if not line:
        return False
    if line.startswith("#"):
        return True
    if len(line) > 90 or len(line.split()) > 12 or " | " in line or re.search(r"[.!?;,]$", line):
        return False
    return sum(c.isdigit() for c in line) / len(line) < 0.25  # a figure line is data, not a label


def size(lines: list[str]) -> int:
    return sum(len(x) + 1 for x in lines)


def split_text(text: str) -> list[str]:
    """Greedy paragraph packing, except that a heading is never left at the end of a chunk: it travels to the start
    of the next one, so the text under "NRI brokerage charges" cannot be read as a general rate. At most
    MAX_CARRY_LINES short lines travel (a menu or a table of labels is not one heading), and no chunk, carried lines
    included, exceeds MAX_CHARS."""
    paras = [p.strip() for p in text.split("\n") if p.strip() and not is_nav(p)]
    buf: list[str] = []
    out: list[str] = []

    def flush() -> None:
        """Emit the buffer, keeping its trailing heading lines (few and short) as the start of the next chunk."""
        nonlocal buf
        if buf and len(buf) <= MAX_CARRY_LINES and size(buf) <= MAX_CARRY_CHARS and all(is_heading(x) for x in buf):
            return  # only a heading so far: wait for the text it introduces
        carry: list[str] = []
        while (
            len(buf) > 1
            and is_heading(buf[-1])
            and len(carry) < MAX_CARRY_LINES
            and size(carry) + len(buf[-1]) + 1 <= MAX_CARRY_CHARS
        ):
            carry.insert(0, buf.pop())
        if buf:
            out.append("\n".join(buf))
        buf = carry

    for p in paras:
        while size(buf) + len(p) > MAX_CHARS:  # does not fit: flush, then hard-split at a sentence or space boundary
            flush()
            room = MAX_CHARS - size(buf)
            if len(p) <= room:
                break
            i, j = p.rfind(". ", 0, room), p.rfind(" ", 0, room)
            cut = i + 1 if i > 0 else j if j > 0 else room
            out.append("\n".join([*buf, p[:cut].strip()]))
            buf = []
            p = p[cut:].strip()
        if buf and size(buf) + len(p) > TARGET:
            flush()
        buf.append(p)
    flush()
    if buf:  # trailing headings with nothing after them
        out.append("\n".join(buf))
    return [c for c in out if len(c) >= MIN_CHARS]


def chunk_document(source_id: str, section: str, text: str) -> list[ChunkDraft]:
    return [
        ChunkDraft(chunk_id(source_id, section, n, c), n, c, hashlib.sha256(c.encode()).hexdigest())
        for n, c in enumerate(split_text(text))
    ]
