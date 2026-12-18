import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ActionCard } from "@/components/ActionCard";
import type { PendingActionItem } from "@/lib/types";

const noop = async () => {};

function card(over: Partial<PendingActionItem>, props: Record<string, unknown> = {}) {
  const action: PendingActionItem = {
    id: 7,
    type: "GMAIL_DRAFT_PULSE",
    status: "executed",
    error: null,
    external_ref: "A-7",
    external_url: "https://mail.google.com/mail/u/0/#drafts?compose=abc",
    weekly_run: { iso_year: 2026, iso_week: 48 },
    destination: { kind: "gmail_draft", heading: "Weekly Pulse 2026-W48", to: ["reader@example.com"], subject: "Weekly Pulse 2026-W48" },
    payload_preview: "Body ref: A-7",
    payload_hash: "a".repeat(64),
    validators: [],
    approved_by: "approver@example.com",
    send: { enabled: true, can_send: true, action_id: null, status: null, url: null },
    ...over,
  };
  return renderToStaticMarkup(
    React.createElement(ActionCard, {
      action,
      onApprove: noop,
      onReject: noop,
      onMarkVerified: noop,
      onReload: noop,
      onSend: noop,
      canDecide: true,
      ...props,
    }),
  );
}

describe("ActionCard review and send", () => {
  it("offers Review draft and Send email on an executed, sendable draft", () => {
    const html = card({});
    expect(html).toContain("Review draft in Gmail");
    expect(html).toContain("https://mail.google.com/mail/u/0/#drafts?compose=abc");
    expect(html).toContain("Send email");
  });

  it("does not offer Send to a support user, or when sending is switched off", () => {
    expect(card({}, { canDecide: false })).not.toContain("Send email");
    const off = card({ send: { enabled: false, can_send: false, action_id: null, status: null, url: null } });
    expect(off).not.toContain("Send email");
    expect(off).toContain("switched off");
  });

  it("shows Sent instead of the button once the email went out", () => {
    const html = card({ send: { enabled: true, can_send: false, action_id: 9, status: "executed", url: "https://mail.google.com/mail/u/0/#sent" } });
    expect(html).toContain("Sent");
    expect(html).not.toContain("Send email");
  });

  it("offers Review document for an executed doc action and never a Send button", () => {
    const html = card({
      type: "GDOC_APPEND_PULSE",
      external_url: "https://docs.google.com/document/d/abc/edit",
      destination: { kind: "google_doc", heading: "Weekly Pulse 2026-W48" },
      send: null,
    });
    expect(html).toContain("Review document");
    expect(html).not.toContain("Send email");
  });

  it("explains that a new document will be created when none is configured", () => {
    const html = card({
      type: "GDOC_APPEND_PULSE",
      status: "awaiting_approval",
      external_url: null,
      destination: { kind: "google_doc", heading: "Weekly Pulse 2026-W48", new_doc: true },
      send: null,
    });
    expect(html).toContain("a new Google Doc is created");
  });
});

describe("ActionCard email preview", () => {
  const html = "<html><body><h1>Week 48</h1><script>alert(1)</script></body></html>";

  it("shows the exact HTML in a frame with every sandbox permission off", () => {
    const out = card({ payload_html: html });
    expect(out).toContain("<iframe");
    expect(out).toMatch(/sandbox=""/);
    expect(out).toContain("Email as sent");
    expect(out).toContain("Plain text");
  });

  it("falls back to the plain-text preview when an action has no HTML", () => {
    const out = card({ payload_html: null });
    expect(out).not.toContain("<iframe");
    expect(out).not.toContain("Email as sent");
  });
});
