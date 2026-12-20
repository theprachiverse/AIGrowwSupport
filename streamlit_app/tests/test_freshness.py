"""The freshness stamp and the decision to restart a process that keeps old code in memory."""

import os
import sys

from streamlit_app import freshness


def test_decide_covers_new_same_changed_and_unstamped_processes():
    assert freshness.decide(None, "a", core_loaded=False) == "fresh"
    assert freshness.decide("a", "a", core_loaded=True) == "same"
    assert freshness.decide("a", "b", core_loaded=True) == "reset"
    assert (
        freshness.decide(None, "a", core_loaded=True) == "reset"
    )  # started by older code that kept no stamp


def test_stamp_changes_when_a_watched_file_changes(tmp_path, monkeypatch):
    f = tmp_path / "rules.yaml"
    f.write_text("a: 1\n")
    monkeypatch.setattr(freshness, "ROOT", tmp_path)
    monkeypatch.setattr(freshness, "WATCH", ((tmp_path, "*.yaml"),))
    before = freshness.code_stamp()
    assert before == freshness.code_stamp()
    f.write_text("a: 22\n")
    assert freshness.code_stamp() != before


def test_reset_drops_app_and_ui_modules_but_not_others(monkeypatch):
    import streamlit  # noqa: F401  (must stay imported)

    for name in ("app", "app.fake_backend", "streamlit_app.fake_page", "appendix"):
        monkeypatch.setitem(sys.modules, name, type(sys)(name))
    dropped = freshness.reset()
    assert (
        "app.fake_backend" in dropped
        and "streamlit_app.fake_page" in dropped
        and "app" in dropped
    )
    assert "appendix" in sys.modules and "streamlit" in sys.modules


def test_ensure_current_records_the_stamp_and_is_stable(monkeypatch):
    monkeypatch.delenv(freshness.STAMP_ENV, raising=False)
    monkeypatch.delitem(sys.modules, "streamlit_app.core", raising=False)
    assert freshness.ensure_current() == "fresh"
    assert os.environ[freshness.STAMP_ENV] == freshness.code_stamp()
    assert freshness.ensure_current() == "same"


def test_ensure_current_does_not_reset_in_place_unless_hot_reload_is_on(monkeypatch):
    """Each in-place reset leaked ~130 MB on the free Streamlit Cloud app (limit ~1 GB), so it is opt-in."""
    monkeypatch.setitem(
        sys.modules, "streamlit_app.core", type(sys)("streamlit_app.core")
    )
    monkeypatch.setenv(freshness.STAMP_ENV, "an-older-stamp")
    monkeypatch.delenv("GW_HOT_RELOAD", raising=False)
    called = []
    monkeypatch.setattr(freshness, "reset", lambda: called.append(1) or [])
    assert freshness.ensure_current() == "same" and not called
    monkeypatch.setenv(freshness.STAMP_ENV, "an-older-stamp")
    monkeypatch.setenv("GW_HOT_RELOAD", "1")
    assert freshness.ensure_current() == "reset" and called
