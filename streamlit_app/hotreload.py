"""Keep the display modules in step with the files on disk.

Streamlit re-runs a page script on every interaction, but a module it imported (`theme`, `labels`) stays in memory for the life of
the server process. When Community Cloud deploys a new commit it swaps the files and may keep the process, so the pages are new
while `theme` is still the old module: `AttributeError: module 'streamlit_app.theme' has no attribute 'agent_trace'`.
Each of those modules records a hash of its own source when it is imported; `refresh()` compares it with the file now and reloads
the module when they differ. `core` is deliberately not reloaded: it owns the cached runtime (database, worker thread).
"""

from __future__ import annotations

import hashlib
import importlib
import sys
from pathlib import Path

WATCHED = ("labels", "theme")


def source_hash(path: str | Path) -> str:
    return hashlib.sha1(Path(path).read_bytes()).hexdigest()  # noqa: S324 - change detection, not security


def refresh(names: tuple[str, ...] = WATCHED) -> list[str]:
    """Reload any watched, already-imported module whose source changed. Returns the names it reloaded."""
    reloaded = []
    for name in names:
        mod = sys.modules.get(f"streamlit_app.{name}")
        file = getattr(mod, "__file__", None)
        if mod is None or not file:
            continue
        try:
            now = source_hash(file)
        except OSError:
            continue
        if getattr(mod, "SOURCE_HASH", None) != now:
            importlib.reload(mod)
            reloaded.append(name)
    return reloaded
