"""Headless checks of the Streamlit app: the sign-in gate (fail-closed, access codes, roles) and that every page renders.

Run from backend/ with Streamlit installed:  uv pip install streamlit && uv run pytest ../streamlit_app/tests
These are not part of the backend suite (Streamlit is not in the backend lock file).
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
# One database for the whole run: the engine and the worker thread are process-wide and keep it open.
_DB = Path(tempfile.mkdtemp(prefix="gw_streamlit_test_")) / "t.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_DB.as_posix()}"
APP = str(ROOT / "streamlit_app" / "app.py")
PAGES = ["pulse", "approvals", "explainers", "sources"]


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch):
    for k in ("STREAMLIT_LOCAL_DEV_USER", "STREAMLIT_LOCAL_DEV_ROLE", "ACCESS_CODE_APPROVER", "ACCESS_CODE_SUPPORT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("RERANK", "false")
    monkeypatch.setenv("MCP_MODE", "mock")
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.chdir(ROOT)
    for p in (str(ROOT), str(ROOT / "backend")):
        if p not in sys.path:
            sys.path.insert(0, p)
    from streamlit_app import core

    core._failed_codes.clear()  # the lock-out counter is process-wide


def _app() -> AppTest:
    return AppTest.from_file(APP, default_timeout=180)


def _page_text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown) + " " + " ".join(e.value for e in at.error)


def test_nothing_is_shown_when_no_sign_in_is_configured():
    at = _app().run()
    assert not at.exception
    assert any("No sign-in is configured" in e.value for e in at.error)
    assert "Support Queue" not in _page_text(at)  # no navigation, no data


def test_dev_identity_is_ignored_outside_dev(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("STREAMLIT_LOCAL_DEV_USER", "someone@example.com")
    at = _app().run()
    assert any("No sign-in is configured" in e.value for e in at.error)


def test_access_code_login(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ACCESS_CODE_APPROVER", "approver-code-123456")
    monkeypatch.setenv("ACCESS_CODE_SUPPORT", "support-code-123456")
    at = _app().run()
    assert not at.exception and not at.error
    assert at.text_input[0].value == ""

    at.text_input[0].input("wrong")  # a form commits its fields on submit, so no run() here
    at.button[0].click().run()
    assert any("not valid" in e.value for e in at.error)
    assert "Hi," not in " ".join(m.value for m in at.sidebar.markdown)  # still signed out

    at.text_input[0].input("support-code-123456")  # a form commits its fields on submit, so no run() here
    at.button[0].click().run()
    assert not at.exception
    side = " ".join(m.value for m in at.sidebar.markdown)
    assert "Hi, Support" in side  # signed in as the support role, not the approver
    assert "Approver" not in side


def test_codes_lock_out_after_repeated_failures(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ACCESS_CODE_APPROVER", "approver-code-123456")
    from streamlit_app import core

    at = _app().run()
    for _ in range(core.MAX_FAILED_CODES):
        at.text_input[0].input("guess")  # a form commits its fields on submit, so no run() here
        at.button[0].click().run()
    at.text_input[0].input(
        "approver-code-123456"
    )  # a form commits its fields on submit, so no run() here  # even the right code is refused while locked
    at.button[0].click().run()
    assert any("Too many" in e.value for e in at.error)
    assert "Hi," not in " ".join(m.value for m in at.sidebar.markdown)  # still signed out


def test_every_page_renders(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STREAMLIT_LOCAL_DEV_USER", "dev@example.com")
    at = _app().run()
    assert not at.exception and not at.error
    for page in PAGES:
        at.switch_page(f"views/{page}.py").run()
        assert not at.exception, (page, [e.value for e in at.exception])
        assert not at.error, (page, [e.value for e in at.error])


def test_process_env_is_not_polluted_with_the_dev_user():
    assert os.environ.get("STREAMLIT_LOCAL_DEV_USER") is None


def test_pulse_defaults_to_a_week_that_has_reviews(monkeypatch: pytest.MonkeyPatch):
    """An empty week used to be the default and ended in 'needs attention: no reviews'. It must follow the data."""
    monkeypatch.setenv("STREAMLIT_LOCAL_DEV_USER", "dev@example.com")
    from app.db.base import session_scope
    from app.pipelines.weekly import ingest

    csv = ROOT / "data" / "incoming" / "reviews-2026-W37_to_2026-W48.csv"
    if not csv.exists():
        pytest.skip("real reviews CSV is not in this checkout (it is gitignored)")
    with session_scope() as s:
        ingest.import_csv(s, csv, "test")
        s.commit()
    at = _app().run()
    at.switch_page("views/pulse.py").run()
    assert not at.exception, [e.value for e in at.exception]
    years = [n for n in at.number_input if n.key == "wk_year"]
    weeks = [n for n in at.number_input if n.key == "wk_week"]
    assert (years[0].value, weeks[0].value) == (2026, 48)
