"""Process-wide corpus store and allowlist (lazy; the numpy index is ~280 MB, so it loads once)."""

from functools import lru_cache
from typing import Any

from app.settings import settings

from .sources import Allowlist, allowlist_from_corpus, load_allowlist


@lru_cache(maxsize=1)
def get_store() -> Any:
    from .search import LocalIndex

    return LocalIndex(max_tier=1)  # tier 1 = official/citable only; tier 2/3 never reach the answer agent


@lru_cache(maxsize=1)
def get_allowlist() -> Allowlist:
    yaml_list = load_allowlist()
    if yaml_list.config.sources and settings.sources_mode == "yaml":
        return yaml_list
    # DEV fallback: official tier-1 URLs from the local index (see Docs/status.md "Allowlist")
    store = get_store()
    urls = {m["url"]: m["title"] for m in store.meta if m["tier"] == 1}
    return allowlist_from_corpus(urls)
