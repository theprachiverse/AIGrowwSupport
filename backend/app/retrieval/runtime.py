"""Process-wide corpus store and allowlist (lazy; the numpy index is ~280 MB, so it loads once)."""

from functools import lru_cache
from pathlib import Path
from typing import Any

from app.settings import settings

from .sources import Allowlist, allowlist_from_corpus, load_allowlist


@lru_cache(maxsize=1)
def get_store() -> Any:
    from .search import INDEX_DIR, LocalIndex

    # INDEX_DIR wins; else the compact production bundle (build_prod_index) when present; else the full local index.
    bundle = INDEX_DIR.parent / "prod_index"
    index_dir = settings.index_dir or (bundle if (bundle / "index.npy").exists() else None)
    return LocalIndex(max_tier=1, index_dir=Path(index_dir) if index_dir else None)  # tier 1 = official/citable only


@lru_cache(maxsize=1)
def get_allowlist() -> Allowlist:
    yaml_list = load_allowlist()
    if yaml_list.config.sources and settings.sources_mode == "yaml":
        return yaml_list
    # DEV fallback: official tier-1 URLs from the local index (see Docs/status.md "Allowlist")
    store = get_store()
    urls = {m["url"]: m["title"] for m in store.meta if m["tier"] == 1}
    return allowlist_from_corpus(urls)
