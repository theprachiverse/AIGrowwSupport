"""Chunk corpus JSONL -> embed (bge-small) -> data/index/<source>.npy + <source>.meta.jsonl.
Usage: uv run --python 3.12 python scripts/ml/build_index.py [--source groww-glossary ...] [--limit-docs N] [--force]
Resumable per source: skips a source whose index is newer than its corpus file (use --force to redo)."""
import winenv  # noqa: F401  (must precede fastembed)
import argparse, glob, json, os, re, time
import numpy as np
from fastembed import TextEmbedding

CORPUS, INDEX = "data/corpus", "data/index"
MODEL = "BAAI/bge-small-en-v1.5"
TARGET, MAXC = 900, 1400  # chars per chunk (soft target / hard max)


HELP_KEEP = re.compile(r"/help/(mutual-funds|payments|my-account)/|kyc", re.I)

def wanted(d) -> bool:
    """Index filter. Help-center: keep mutual-fund, payments, my-account and KYC articles; stock-trading/credit/FD/gold/US-stock
    answers stay in the corpus but out of the index so a stock-order question can't match a mutual-fund answer."""
    if d.get("kind") == "help_index": return False  # title-only list page (answers sit behind a disallowed API): nothing to answer or cite
    return True  # help-center: ALL categories are indexed (stocks/demat/account FAQs are core support questions)


def is_nav(p: str) -> bool:
    """Leftover menu/footer lines: many short ' | ' separated items and almost no sentences."""
    return p.count(" | ") >= 4 and len(re.findall(r"[.!?](\s|$)", p)) < 2


def is_heading(line: str) -> bool:
    """Same rule as backend/app/retrieval/chunk.py (keep in sync): a short label line that introduces the text after it."""
    line = line.strip()
    if not line: return False
    if line.startswith("#"): return True
    if len(line) > 90 or len(line.split()) > 12 or " | " in line or re.search(r"[.!?;,]$", line): return False
    return sum(c.isdigit() for c in line) / len(line) < 0.25


def size(lines): return sum(len(x) + 1 for x in lines)


def chunk(text: str):
    """Paragraph-aware chunks. A heading is never left at the end of a chunk: it moves to the start of the next one, so
    the text under 'NRI brokerage charges' cannot be read as a general rate. At most 2 short lines travel and no chunk
    exceeds MAXC (keep in sync with backend/app/retrieval/chunk.py split_text)."""
    paras = [p.strip() for p in text.split("\n") if p.strip() and not is_nav(p)]
    buf, out = [], []
    def flush():
        nonlocal buf
        if buf and len(buf) <= 2 and size(buf) <= 200 and all(is_heading(x) for x in buf): return
        carry = []
        while len(buf) > 1 and is_heading(buf[-1]) and len(carry) < 2 and size(carry) + len(buf[-1]) + 1 <= 200:
            carry.insert(0, buf.pop())
        if buf: out.append("\n".join(buf))
        buf = carry
    for p in paras:
        while size(buf) + len(p) > MAXC:  # does not fit: flush, then hard-split at a sentence or space boundary
            flush()
            room = MAXC - size(buf)
            if len(p) <= room: break
            i, j = p.rfind(". ", 0, room), p.rfind(" ", 0, room)
            cut = i + 1 if i > 0 else j if j > 0 else room
            out.append("\n".join([*buf, p[:cut].strip()])); buf = []
            p = p[cut:].strip()
        if buf and size(buf) + len(p) > TARGET: flush()
        buf.append(p)
    flush()
    if buf: out.append("\n".join(buf))  # trailing headings with nothing after them
    return [c for c in out if len(c) >= 80]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", nargs="*"); ap.add_argument("--limit-docs", type=int, default=0)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    os.makedirs(INDEX, exist_ok=True)
    model = TextEmbedding(MODEL)
    def tier_of(p):
        line = open(p, encoding="utf-8").readline()
        return json.loads(line)["tier"] if line.strip() else 9  # empty file (crawl yielded nothing) sorts last
    paths = [p for p in glob.glob(f"{CORPUS}/*.jsonl") if os.path.getsize(p) > 0]
    for path in sorted(paths, key=lambda p: (tier_of(p), p)):  # citable tiers first
        name = os.path.basename(path)[:-6]
        if a.source and name not in a.source: continue
        npy, meta = f"{INDEX}/{name}.npy", f"{INDEX}/{name}.meta.jsonl"
        if not a.force and os.path.exists(npy) and os.path.getmtime(npy) > os.path.getmtime(path):
            print(f"[{name}] up to date"); continue
        chunks, metas = [], []
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f):
                if a.limit_docs and i >= a.limit_docs: break
                d = json.loads(line)
                if not wanted(d): continue
                for j, c in enumerate(chunk(d["text"])):
                    chunks.append(f'{d["title"]}\n{c}')
                    metas.append({"url": d["url"], "title": d["title"], "tier": d["tier"], "kind": d["kind"],
                                  "source": d["source"], "chunk": j, "text": c})
        print(f"[{name}] {len(chunks)} chunks; embedding...", flush=True)
        t, vecs = time.time(), []
        for k in range(0, len(chunks), 512):
            vecs.extend(model.embed(chunks[k:k + 512], batch_size=64))
            if (k // 512) % 10 == 9: print(f"[{name}] {k + 512}/{len(chunks)}  {(k + 512) / (time.time() - t):.0f} chunks/s", flush=True)
        np.save(npy, np.asarray(vecs, dtype=np.float32))
        with open(meta, "w", encoding="utf-8") as f:
            for m in metas: f.write(json.dumps(m, ensure_ascii=False) + "\n")
        print(f"[{name}] done in {time.time() - t:.0f}s")

if __name__ == "__main__":
    main()


