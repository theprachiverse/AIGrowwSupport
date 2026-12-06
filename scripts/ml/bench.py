import winenv, json, time
from fastembed import TextEmbedding
texts = []
for l in open("data/corpus/groww-blog.jsonl", encoding="utf-8"):
    texts.append(json.loads(l)["text"][:900])
    if len(texts) >= 192: break
for kw in ({}, {"threads": 8}, {"threads": 4}):
    m = TextEmbedding("BAAI/bge-small-en-v1.5", **kw)
    list(m.embed(texts[:16]))
    t = time.time(); list(m.embed(texts, batch_size=32)); print(kw, f"{len(texts)/(time.time()-t):.1f} chunks/s", flush=True)
