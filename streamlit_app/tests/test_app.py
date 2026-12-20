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


def _nav_text(at: AppTest) -> str:
    """Everything the top bar says: the brand, the account menu and the user chip are st.html, not st.markdown."""
    return " ".join(e.value for e in at.get("html")) + " " + " ".join(m.value for m in at.markdown)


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
    assert "Hi," not in _nav_text(at)  # still signed out

    at.text_input[0].input("support-code-123456")  # a form commits its fields on submit, so no run() here
    at.button[0].click().run()
    assert not at.exception
    side = _nav_text(at)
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
    assert "Hi," not in _nav_text(at)  # still signed out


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


def test_pulse_needs_no_csv_and_defaults_to_the_last_full_week(monkeypatch: pytest.MonkeyPatch):
    """Run weekly loop is the whole flow (reviews come from the Play Store); the CSV upload is an optional extra."""
    monkeypatch.setenv("STREAMLIT_LOCAL_DEV_USER", "dev@example.com")
    from datetime import date, timedelta

    at = _app().run()
    at.switch_page("views/pulse.py").run()
    assert not at.exception, [e.value for e in at.exception]
    iso = (date.today() - timedelta(days=7)).isocalendar()
    assert [n.value for n in at.number_input if n.key == "wk_year"] == [iso[0]]
    assert [n.value for n in at.number_input if n.key == "wk_week"] == [iso[1]]
    assert any(b.label == "Run weekly loop" for b in at.button)
    assert not any(
        "Upload" in b.label for b in at.button
    )  # the CSV is optional: it lives in a popover, never a required step
    assert at.get(
        "file_uploader"
    )  # ...and it is still there (the Next.js app had it; the backend endpoint is unchanged)


# ---------------------------------------------------------------- design system (assets/gw.css, assets/gw.js)
import re  # noqa: E402

ASSETS = ROOT / "streamlit_app" / "assets"


def _css() -> str:
    return (ASSETS / "gw.css").read_text(encoding="utf-8")


def _tokens(selector: str) -> dict[str, str]:
    block = re.search(re.escape(selector) + r"\s*\{(.*?)\n\}", _css(), re.S)
    assert block, selector
    return dict(re.findall(r"--gw-([a-z0-9-]+):\s*([^;]+);", block.group(1)))


def _rgba(v: str) -> tuple[float, float, float, float]:
    v = v.strip()
    if v.startswith("#"):
        h = v[1:]
        h = "".join(c * 2 for c in h) if len(h) == 3 else h
        return (*(float(int(h[i : i + 2], 16)) for i in (0, 2, 4)), 1.0)
    p = [float(x) for x in re.match(r"rgba?\(([^)]+)\)", v).group(1).split(",")]  # type: ignore[union-attr]
    return (p[0], p[1], p[2], p[3] if len(p) > 3 else 1.0)


def _over(fg: tuple, bg: tuple) -> tuple:
    return (*(fg[i] * fg[3] + bg[i] * (1 - fg[3]) for i in range(3)), 1.0)


def _lum(c: tuple) -> float:
    f = lambda x: x / 255 / 12.92 if x / 255 <= 0.03928 else ((x / 255 + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def _contrast(fg: str, bg: str, behind: str | None = None) -> float:
    b = _rgba(bg) if behind is None else _over(_rgba(bg), _rgba(behind))
    a = _over(_rgba(fg), b)
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


THEMES = {"light": ":root", "dark": 'html[data-gw="dark"]'}  # light is the default, dark overrides it


SHARED = {"sans", "mono", "r", "r-sm", "r-xs", "h"}  # fonts, radii and sizes live in :root only


def test_both_themes_define_the_same_tokens():
    light, dark = set(_tokens(THEMES["light"])) - SHARED, set(_tokens(THEMES["dark"])) - SHARED
    assert light == dark, f"light only: {sorted(light - dark)}; dark only: {sorted(dark - light)}"


def test_light_tokens_are_the_base_and_system_is_the_default_choice():
    css = _css()
    assert "color-scheme: light" in re.search(r":root\s*\{(.*?)\n\}", css, re.S).group(1)  # nothing matches: light
    js = (ASSETS / "gw.js").read_text(encoding="utf-8")
    assert 'return v === "light" || v === "dark" ? v : "system"' in js  # nothing saved, or junk saved: follow the system
    assert 'matchMedia("(prefers-color-scheme: dark)")' in js and "data-gw-pref" in js


def test_dark_system_gets_the_dark_palette_from_the_first_paint():
    """The media-query copy of the dark tokens must stay identical to the data-gw=dark block, and must not apply once the
    user has chosen Light (otherwise a dark system could never show the light theme)."""
    css = _css()
    media = re.search(r'@media \(prefers-color-scheme: dark\) \{\s*:root:not\(\[data-gw="light"\]\) \{(.*?)\n  \}', css, re.S)
    assert media, "missing prefers-color-scheme block"
    assert dict(re.findall(r"--gw-([a-z0-9-]+):\s*([^;]+);", media.group(1))) == _tokens(THEMES["dark"])
    assert "color-scheme: dark" in media.group(1)


@pytest.mark.parametrize("theme_name", list(THEMES))
def test_text_colours_meet_wcag_aa_in_both_themes(theme_name: str):
    t = _tokens(THEMES[theme_name])
    for fg, bg in [("text", "bg"), ("text", "surface"), ("text-2", "surface"), ("text-2", "bg"), ("text-3", "surface"),
                   ("text-3", "bg"), ("text-3", "surface-2"), ("accent-text", "surface"), ("accent-text", "bg"),
                   ("on-accent", "accent")]:  # fmt: skip
        assert _contrast(t[fg], t[bg]) >= 4.5, (theme_name, fg, bg, _contrast(t[fg], t[bg]))
    for tone in ("ok", "warn", "err", "info"):  # chip text on its tinted background, over a panel
        assert _contrast(t[f"{tone}-text"], t[f"{tone}-soft"], t["surface"]) >= 4.5, (theme_name, tone)
    assert _contrast(t["accent-text"], t["accent-soft"], t["surface"]) >= 4.5


def test_stylesheet_is_safe_to_send_through_st_html():
    """st.html sanitises its input: an angle bracket anywhere in the CSS (even inside a comment) makes it drop the whole
    stylesheet, which once turned every screen into unstyled text. Keep the files bracket-free."""
    for name in ("gw.css", "gw.js"):
        text = (ASSETS / name).read_text(encoding="utf-8")
        assert "<" not in text, f"{name} contains '<'"
    css = _css()
    assert css.count("{") == css.count("}")
    assert css.count("/*") == css.count("*/")


def test_theme_switch_and_fonts_are_shipped():
    html = _theme_switch_html()
    assert all(f'data-mode="{m}"' in html for m in ("light", "dark", "system"))
    assert html.count('aria-pressed="true"') == 1 and 'data-mode="system" aria-pressed="true"' in html  # System starts pressed
    js = (ASSETS / "gw.js").read_text(encoding="utf-8")
    assert "growwai-theme" in js and "data-gw" in js
    for f in ("inter-latin.woff2", "jetbrains-mono-latin.woff2"):
        assert (ROOT / "streamlit_app" / "static" / "fonts" / f).stat().st_size > 10_000


def _theme_switch_html() -> str:
    import inspect

    from streamlit_app import theme

    return inspect.getsource(theme.theme_switch)


def test_nav_badges_write_only_numbers():
    from streamlit_app import theme

    out = theme.nav_badges({"approvals": (4, True), "": (10, False), "pulse": (0, False)})
    assert 'content:"4"' in out and 'content:"10"' in out and 'content:"0"' not in out
    assert "<script" not in out and theme.nav_badges({"x": (0, False)}) == ""
    assert theme.NAV_SCOPE in out and "stSidebar" not in out  # badges live on the top bar, not on a sidebar


def test_nav_active_marks_the_current_page_and_refuses_odd_paths():
    from streamlit_app import theme

    assert 'href$="approvals"' in theme.nav_active("approvals")
    default = theme.nav_active("")  # the default page's link has no path
    assert 'href=""' in default and ":not([href])" in default
    for bad in ('x"] {display:none} a[href$="', "a b", "<script>", "../x"):
        assert theme.nav_active(bad) == "", bad  # the value ends up inside CSS, so only plain url paths pass


def test_navigation_is_a_top_bar_not_a_sidebar(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STREAMLIT_LOCAL_DEV_USER", "dev@example.com")
    at = _app().run()
    assert not at.exception and not at.error
    assert not at.sidebar.children  # nothing in a sidebar, so there is no open/close control to break
    text = _nav_text(at)
    assert "GrowwAI" in text and "Hi, Developer" in text  # brand and account menu are in the page
    assert 'data-mode="light"' in text and 'data-mode="dark"' in text  # the theme switch is in the top bar too
    assert 'aria-label="Light theme"' in text  # icon-only buttons must still be named for screen readers


def test_markup_helpers_escape_everything():
    from streamlit_app import theme

    evil = '<img src=x onerror=alert(1)>"'
    for out in (
        theme.chip(evil),
        theme.quote(evil, evil),
        theme.rank_row(1, evil, 3, 5, True, 10, evil),
        theme.route_chip(evil),
    ):
        assert "<img" not in out.lower() and "<script" not in out.lower()  # angle brackets arrive escaped
    assert theme.week_period(2026, 49) == "30 Nov – 06 Dec 2026"
