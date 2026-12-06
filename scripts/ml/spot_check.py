"""Print the top hits for a few questions (default: the concept questions that used to miss).
Usage: uv run --python 3.12 python scripts/ml/spot_check.py ["question 1" "question 2" ...]"""
import winenv  # noqa: F401
import sys
from search import Retriever

DEFAULT = ["What is the difference between direct and regular mutual fund plans?", "What is an index fund?",
           "What is an open-ended vs close-ended fund?"]
r = Retriever(2)
for q in sys.argv[1:] or DEFAULT:
    print("\nQ:", q)
    for h in r.search(q, 3):
        print(f"   T{h['tier']} rerank={h['rerank']:.2f}  {h['title'][:60]}  ...{h['url'][-50:]}")
