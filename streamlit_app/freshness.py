"""Make a running server pick up a new deploy.

Community Cloud swaps the files on a push but may keep the Python process. Pages are scripts and run again, but everything they
imported stays in memory: the `app.*` backend (prompts, policy, retrieval index, reviewer rules), `streamlit_app.core` with its
cached runtime and its worker thread. Found live on 2026-12-20: a push with new reviewer rules and a new search index still
answered with the old ones. `hotreload` only covers `theme` and `labels`, and it is itself an old module in such a process.

`ensure_current()` is the first thing the entry script runs. It keeps a stamp of the code and data files in the process
environment (which survives script reruns). When the stamp changes, or when a process started by older code (no stamp, but
`core` already imported) meets this code, it stops the worker, drops every app module and every Streamlit cache, and lets the
rest of the script start the system again from the files on disk. Rows in the database are untouched.
"""

from __future__ import annotations

import hashlib
import os
import sys
import threading
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
STAMP_ENV = "GW_CODE_STAMP"
# (folder, glob): the code, the prompts and rules, and the search index files whose size and time identify them
WATCH = (
    (ROOT / "backend" / "app", "**/*.py"),
    (ROOT / "backend" / "app", "**/*.md"),
    (ROOT / "backend" / "config", "*.yaml"),
    (ROOT / "streamlit_app", "*.py"),
    (ROOT / "streamlit_app", "views/*.py"),
    (ROOT / "data" / "prod_index", "*"),
)


def code_stamp() -> str:
    """One hash of the name, size and modification time of every watched file (no file is read)."""
    h = hashlib.sha1(usedforsecurity=False)
    for folder, pattern in WATCH:
        for p in sorted(folder.glob(pattern)):
            if "__pycache__" in p.parts or not p.is_file():
                continue
            st = p.stat()
            h.update(f"{p.relative_to(ROOT)}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    return h.hexdigest()


def decide(
    seen: str | None, now: str, core_loaded: bool
) -> Literal["fresh", "same", "reset"]:
    """fresh: a new process, just record the stamp. same: nothing changed. reset: the code changed under a running process
    (or the process was started by older code that kept no stamp)."""
    if seen == now:
        return "same"
    if seen is None and not core_loaded:
        return "fresh"
    return "reset"


def _stop_worker() -> None:
    worker = sys.modules.get("app.worker")
    if worker is None:
        return
    for t in threading.enumerate():
        if t.name == "worker":
            worker.stop_thread(t, timeout=20.0)


def _dispose_engine() -> None:
    base = sys.modules.get("app.db.base")
    if base is not None:
        try:
            base.get_engine().dispose()
        except Exception:  # noqa: BLE001 - the engine is rebuilt anyway
            pass


def reset() -> list[str]:
    """Stop the worker and forget every backend and UI module and every cache. Returns the module names dropped."""
    import streamlit as st

    _stop_worker()
    _dispose_engine()
    dropped = [
        m
        for m in sys.modules
        if m in ("app", "streamlit_app") or m.startswith(("app.", "streamlit_app."))
    ]
    for m in dropped:
        sys.modules.pop(m, None)
    st.cache_resource.clear()
    st.cache_data.clear()
    return dropped


def ensure_current() -> str:
    """Call first thing in the entry script. Returns what it did: fresh, same or reset."""
    now = code_stamp()
    action = decide(os.environ.get(STAMP_ENV), now, "streamlit_app.core" in sys.modules)
    if action == "reset" and os.environ.get("GW_HOT_RELOAD") != "1":
        # Dropping and re-importing the backend in place leaves the old copy behind: measured +130 MB per reset on a 560 MB
        # baseline, which pushed the free Community Cloud app over its ~1 GB limit. Off unless asked for (local development);
        # a Reboot from the Streamlit dashboard loads the latest code with nothing left over.
        action = "same"
    if action == "reset":
        n = len(reset())
        print(
            f"[freshness] code or data changed under a running process: dropped {n} modules, restarting the backend",
            flush=True,
        )
    os.environ[STAMP_ENV] = now
    return action
