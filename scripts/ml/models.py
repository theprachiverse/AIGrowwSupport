import winenv, json, time
from fastembed import TextEmbedding
for m in TextEmbedding.list_supported_models():
    n = m["model"]
    if any(s in n.lower() for s in ("bge-small", "minilm", "-q")): print(n, m["dim"], m.get("size_in_GB"))
