import winenv  # noqa: F401  (must precede fastembed)
import json, time
from fastembed import TextEmbedding
docs = []
with open("data/corpus/groww-glossary.jsonl", encoding="utf-8") as f:
    for i, line in enumerate(f):
        if i >= 32: break
        docs.append(json.loads(line)["text"][:1500])
m = TextEmbedding("BAAI/bge-small-en-v1.5")
t = time.time()
v = list(m.embed(docs))
print("dim", len(v[0]), "docs", len(v), f"{time.time()-t:.1f}s")

