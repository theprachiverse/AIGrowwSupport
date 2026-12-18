"""The weekly pulse as an HTML email: safe by construction, covered by the approval hash, sent as HTML."""

import re

import pytest
from sqlalchemy import select

from app.approvals import actions, executor
from app.approvals.email_html import PulseEmail, ThemeRow, render_pulse_email, visible_text
from app.approvals.errors import Conflict
from app.db.models import McpMockCall, PendingAction
from app.settings import settings
from tests.pipelines.test_approvals import APPROVER, approve, ready  # noqa: F401  (fixture + helper)
from tests.pipelines.test_weekly_loop import csv_path, go, reviews, write_csv  # noqa: F401


def sample(**over) -> PulseEmail:
    base = dict(
        week_label="Week 48",
        period="23 Nov – 29 Nov 2026",
        reviews=602,
        themes_total=3,
        short_excluded=404,
        top=[
            ThemeRow("High Brokerage & Hidden Fees", 60, "Users report <b>excessive</b> charges."),
            ThemeRow("Easy Interface", 130),
        ],
        all_theme_reviews=198,
        confusion="Why are brokerage charges high?",
        quotes=['Too "expensive" <script>alert(1)</script> & slow'],
        actions=["Show the fee breakdown before the order is placed"],
        repeated=[("What is the exit load?", 6)],
        explainer_title="Groww Stock Charges Explained",
        explainer_bullets=["Account opening costs ₹0."],
        explainer_links=["https://groww.in/pricing", "javascript:alert(1)", "http://insecure.example/x"],
    )
    return PulseEmail(**{**base, **over})


def test_every_piece_of_text_is_escaped_and_nothing_is_active():
    html = render_pulse_email(sample(), "ref: A-9")
    assert "<script" not in html.lower()
    assert "&lt;script&gt;" in html and "&lt;b&gt;excessive&lt;/b&gt;" in html and "&amp; slow" in html
    assert not re.search(r"\son\w+\s*=", html, re.I) and "<iframe" not in html and "<form" not in html
    assert "<img" not in html and "@import" not in html and "url(" not in html, "no remote content to load"


def test_only_https_links_are_links():
    html = render_pulse_email(sample(), "ref: A-9")
    hrefs = re.findall(r'href="([^"]+)"', html)
    assert hrefs == ["https://groww.in/pricing"]
    assert "insecure.example" not in html and "javascript:" not in html.lower()  # dropped, not shown


def test_the_email_carries_the_pulse_sections_and_the_ref_marker():
    html = render_pulse_email(sample(), "ref: A-9")
    text = visible_text(html)
    for needle in (
        "Week 48",
        "23 Nov – 29 Nov 2026",
        "602",
        "reviews analysed",
        "High Brokerage & Hidden Fees",
        "60 reviews",
        "30%",
        "Recurring confusion",
        "What users said",
        "Repeated support questions",
        "6× this week",
        "Action ideas",
        "Canonical explainer: Groww Stock Charges Explained",
        "groww.in",
        "ref: A-9",
    ):
        assert needle in text, needle
    assert len(html.encode()) < 60_000  # well under Gmail's clipping point (about 102 KB)


def test_a_quiet_week_still_renders():
    html = render_pulse_email(
        sample(top=[], repeated=[], quotes=[], explainer_bullets=[], explainer_links=[]), "ref: A-1"
    )
    assert (
        "Weekly Product Pulse" in html
        and "Repeated support questions" not in html
        and "Canonical explainer" not in html
    )


def test_the_weekly_run_stores_the_html_in_the_approved_payload(factory, ready):  # noqa: F811
    with factory() as s:
        a = s.scalars(select(PendingAction).where(PendingAction.type == "GMAIL_DRAFT_PULSE")).one()
        html = a.payload["html"]
        assert f"ref: A-{a.id}" in html and f"ref: A-{a.id}" in a.payload["body"]
        assert a.payload_hash == actions.action_hash(a.type, a.target, a.payload)  # the hash covers the HTML
        assert "Top themes" in visible_text(html)
        doc = s.scalars(select(PendingAction).where(PendingAction.type == "GDOC_APPEND_PULSE")).one()
        assert "html" not in doc.payload  # only the email is HTML


def test_the_draft_is_created_as_html_and_send_carries_the_same_html(factory, ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "gmail_pulse_to", ["reader@example.com"])
    monkeypatch.setattr(settings, "gmail_send_enabled", True)
    d, h = ready["GMAIL_DRAFT_PULSE"]
    approve(factory, d, h)
    assert executor.execute(d, factory) == "executed"
    with factory() as s, s.begin():
        sid = actions.send_reviewed_draft(s, d, h, APPROVER)
    assert executor.execute(sid, factory) == "executed"
    with factory() as s:
        calls = {c.tool: c.args for c in s.scalars(select(McpMockCall))}
        assert calls["gmail_create_draft"]["body_type"] == "html" and calls["gmail_send_email"]["body_type"] == "html"
        assert (
            f"ref: A-{sid}" in calls["gmail_send_email"]["body"]
            and f"ref: A-{d}" not in calls["gmail_send_email"]["body"]
        )
        send = s.get(PendingAction, sid)
        assert send.approved_hash == actions.action_hash(send.type, send.target, send.payload)  # still hash-bound


def test_an_undecided_draft_can_be_rebuilt_but_an_approved_one_cannot(factory, ready):  # noqa: F811
    d, h = ready["GMAIL_DRAFT_PULSE"]
    with factory() as s, s.begin():
        a = s.get(PendingAction, d)
        a.payload = {"body": a.payload["body"]}  # an older, plain-text draft
        a.payload_hash = actions.action_hash(a.type, a.target, a.payload)
    with factory() as s, s.begin():
        new = actions.refresh_draft_email(s, d)
    with factory() as s:
        a = s.get(PendingAction, d)
        assert "html" in a.payload and a.payload_hash == new == actions.action_hash(a.type, a.target, a.payload)
    approve(factory, d, new)
    with pytest.raises(Conflict), factory() as s, s.begin():
        actions.refresh_draft_email(s, d)


def test_an_executed_plain_draft_is_reissued_as_a_new_html_action_not_edited(factory, ready, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "gmail_pulse_to", ["reader@example.com"])
    d, h = ready["GMAIL_DRAFT_PULSE"]
    with factory() as s, s.begin():
        a = s.get(PendingAction, d)
        a.payload = {"body": a.payload["body"]}  # as created before the HTML layout existed
        a.payload_hash = actions.action_hash(a.type, a.target, a.payload)
        h = a.payload_hash
    approve(factory, d, h)
    assert executor.execute(d, factory) == "executed"
    with pytest.raises(Conflict), factory() as s, s.begin():
        actions.refresh_draft_email(s, d)  # executed: never edited in place
    with factory() as s, s.begin():
        new = actions.reissue_draft_email(s, d)
    with factory() as s:
        old, fresh = s.get(PendingAction, d), s.get(PendingAction, new)
        assert old.status == "executed" and "html" not in old.payload  # untouched
        assert fresh.status == "awaiting_approval" and fresh.id != d and f"ref: A-{new}" in fresh.payload["html"]
        assert fresh.payload_hash == actions.action_hash(fresh.type, fresh.target, fresh.payload)
    with pytest.raises(Conflict, match="already waiting"), factory() as s, s.begin():
        actions.reissue_draft_email(s, d)  # one at a time
