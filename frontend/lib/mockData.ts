import type {
  CanonicalExplainer,
  ClaimEvidence,
  MetricsResponse,
  PendingActionItem,
  QueueItem,
  SourceItem,
  ThemeReviewsResponse,
  WeeklyRunDetail,
  WeeklyRunSummary,
} from "@/lib/types";

const nowMinusMins = (mins: number) => new Date(Date.now() - mins * 60_000).toISOString();

export const INITIAL_QUEUE_ITEMS: QueueItem[] = [
  {
    question: {
      id: 42,
      text: "What is the exit load if I redeem HDFC Mid-Cap Opportunities Fund within 6 months?",
      received_at: nowMinusMins(10),
      pii_redacted: false,
    },
    draft: {
      id: 42,
      route: "CANONICAL_REUSE",
      status: "ready",
      version: 1,
      body: "HDFC Mid-Cap Opportunities Fund levies an exit load of 1.00% if units are redeemed or switched out within 1 year from the date of allotment. No exit load applies for redemptions made after 1 year.",
      citation_url: "https://www.hdfcfund.com/kim/mid-cap-opportunities",
      footer: "Last updated: 05 Dec 2026 · Facts only, not investment advice.",
      routing_note:
        "Route: CANONICAL_REUSE · Agents: Orchestrator → Agentic RAG → Reviewer · Corpus tool calls: 0 (reused CE-2026-W49-01, sim 0.91) · Review: 0 flags",
      explainer_code: "CE-2026-W49-01",
    },
    flags: [],
  },
  {
    question: {
      id: 41,
      text: "Which fund is better for 5 years: HDFC Mid-Cap or Small-Cap?",
      received_at: nowMinusMins(24),
      pii_redacted: false,
    },
    draft: {
      id: 41,
      route: "REFUSE_ADVICE",
      status: "flagged",
      version: 1,
      body: "I cannot recommend or compare specific mutual funds for your portfolio, as that constitutes personalized investment advice. You can review category risk and suitability guidelines in the AMFI Investor Corner before consulting a SEBI-registered investment advisor.",
      citation_url: "https://www.amfiindia.com/investor-corner",
      footer: "Last updated: 05 Dec 2026 · Facts only, not investment advice.",
      routing_note:
        "Route: REFUSE_ADVICE · Guard: deterministic suitability/comparison guard triggered · Agents: Guard → Template → Reviewer · Review: 1 compliance flag",
      explainer_code: null,
    },
    flags: [
      {
        code: "advice_request",
        message: "Flagged: User asked for advice",
        layer: "guard",
      },
    ],
  },
  {
    question: {
      id: 40,
      text: "My PAN is [REDACTED_PAN], is KYC required before starting a SIP?",
      received_at: nowMinusMins(41),
      pii_redacted: true,
    },
    draft: {
      id: 40,
      route: "FACTUAL_LOOKUP",
      status: "ready",
      version: 1,
      body: "Yes, SEBI regulations require completing mutual fund KYC verification linked to your PAN before initiating a Systematic Investment Plan (SIP). Once your KYC status is marked Validated on a KRA, you can start a SIP immediately.",
      citation_url: "https://groww.in/help/mutual-funds/kyc",
      footer: "Last updated: 06 Dec 2026 · Facts only, not investment advice.",
      routing_note:
        "Route: FACTUAL_LOOKUP · PII Firewall masked PAN before LLM call · Agents: Orchestrator → Agentic RAG (2 corpus calls) → Reviewer · Review: 0 flags",
      explainer_code: null,
    },
    flags: [
      {
        code: "pii_redacted",
        message: "PII removed from question",
        layer: "privacy",
      },
    ],
  },
  {
    question: {
      id: 39,
      text: "What is the minimum SIP amount for HDFC Flexi Cap Fund?",
      received_at: nowMinusMins(68),
      pii_redacted: false,
    },
    draft: {
      id: 39,
      route: "FACTUAL_LOOKUP",
      status: "approved",
      version: 1,
      body: "HDFC Flexi Cap Fund permits a minimum SIP investment of ₹100 per installment (and in multiples of ₹1 thereafter) as disclosed in the Scheme Information Document.",
      citation_url: "https://www.hdfcfund.com/kim/flexi-cap",
      footer: "Last updated: 06 Dec 2026 · Facts only, not investment advice.",
      routing_note:
        "Route: FACTUAL_LOOKUP · Agents: Orchestrator → Agentic RAG (1 corpus call) → Reviewer · Review: 0 flags",
      explainer_code: null,
    },
    flags: [],
  },
  {
    question: {
      id: 38,
      text: "Can I change my monthly SIP date from 5th to 15th on Groww?",
      received_at: nowMinusMins(95),
      pii_redacted: false,
    },
    draft: {
      id: 38,
      route: "FALLBACK_NOT_COVERED",
      status: "flagged",
      version: 1,
      body: "I could not confirm the exact steps to modify an active SIP date in the indexed Groww Help articles (Groww Help — SIP Management, HDFC KIM). Please check the Groww Help Centre directly or contact in-app support for account workflow guidance.",
      citation_url: "https://groww.in/help/mutual-funds/exit-load",
      footer: "Last updated: 06 Dec 2026 · Facts only, not investment advice.",
      routing_note:
        "Route: FALLBACK_NOT_COVERED · Agents: Orchestrator → Agentic RAG (2 corpus calls, no grounded match) → Reviewer · Review: 1 flag",
      explainer_code: null,
    },
    flags: [
      {
        code: "not_covered",
        message: "Fallback: Not covered in official corpus",
        layer: "validator",
      },
    ],
  },
];

export const INITIAL_WEEKLY_RUNS: WeeklyRunDetail[] = [
  {
    id: 14,
    iso_year: 2026,
    iso_week: 49,
    revision: 1,
    status: "awaiting_approval",
    step: "create_actions",
    attention_reason: null,
    stats: {
      reviews_analysed: 342,
      short_reviews_excluded: 48,
      date_range: "30 Nov – 06 Dec 2026",
    },
    themes: [
      {
        id: 101,
        label: "Exit Load & Fee Confusion",
        description: "Investors surprised by 1% exit load deductions on SIP redemptions within 365 days.",
        review_count: 118,
        rank: 1,
        is_top3: true,
      },
      {
        id: 102,
        label: "KYC Verification On-Hold",
        description: "Users unsure which KRA holds their KYC status after DigiLocker submission.",
        review_count: 89,
        rank: 2,
        is_top3: true,
      },
      {
        id: 103,
        label: "Redemption Settlement Delays",
        description: "Questions on T+2 / T+3 bank credit timelines for equity mutual fund redemptions.",
        review_count: 64,
        rank: 3,
        is_top3: true,
      },
      {
        id: 104,
        label: "UPI Autopay Failures",
        description: "Mandate authorization drops on select bank UPI handles.",
        review_count: 43,
        rank: 4,
        is_top3: false,
      },
      {
        id: 105,
        label: "Tax Statement Downloads",
        description: "Requests for instant ELSS & capital gains PDF exports.",
        review_count: 28,
        rank: 5,
        is_top3: false,
      },
    ],
    repeated_questions: [
      {
        cluster_id: 501,
        canonical_text: "What is the exit load for HDFC Mid-Cap Opportunities Fund?",
        count: 8,
      },
      {
        cluster_id: 502,
        canonical_text: "Why is my mutual fund KYC status showing On Hold?",
        count: 6,
      },
    ],
    confusion: {
      statement: "1-Year Exit Load Window on Equity Mutual Funds",
      theme_id: 101,
      evidence_review_ids: [8821, 8840, 8902],
    },
    pulse: {
      id: 14,
      word_count: 218,
      status: "validated",
      body: `Groww Weekly Product Pulse — Week 49 (30 Nov – 06 Dec 2026)

Mutual fund exit load transparency and KRA KYC "On Hold" clarity drove 60.5% of negative Play Store feedback this week. Cross-referencing support tickets shows investors frequently misunderstand the 1-year exit load window on equity schemes and Aadhaar-PAN seeding delays during SIP onboarding.

Top themes (342 substantive reviews; 48 short reviews <4 words excluded)
• Exit Load & Fee Confusion (118)
• KYC Verification On-Hold (89)
• Redemption Settlement Delays (64)

Recurring confusion: 1-Year Exit Load Window on Equity Mutual Funds

What users said
• "Charged 1% exit load on my 7-month SIP redemption without clear warning on the confirm screen."
• "KYC stuck On Hold for 4 days even after DigiLocker upload, no clarity on which KRA holds it."
• "Thought exit load only applied in the first month. App should show exact tax & load breakdown."

Repeated support questions (≥5 this week)
• "What is the exit load for HDFC Mid-Cap Opportunities Fund?" (8×)
• "Why is my mutual fund KYC status showing On Hold?" (6×)

Action ideas
1. Surface an inline exit-load estimator pill on the Mutual Fund Redemption confirmation sheet before OTP verification.
2. Display the specific KRA name (CVL / NDML / Karvy) and remediation link when KYC status enters "On Hold".
3. Publish Canonical Explainer CE-2026-W49-01 to the in-app Help Center and Support Queue auto-responder.`,
      actions: [
        "Surface an inline exit-load estimator pill on the Mutual Fund Redemption confirmation sheet before OTP verification.",
        'Display the specific KRA name (CVL / NDML / Karvy) and remediation link when KYC status enters "On Hold".',
        "Publish Canonical Explainer CE-2026-W49-01 to the in-app Help Center and Support Queue auto-responder.",
      ],
      quotes: [
        {
          review_id: 8821,
          rating: 2,
          text: "Charged 1% exit load on my 7-month SIP redemption without clear warning on the confirm screen.",
        },
        {
          review_id: 8840,
          rating: 1,
          text: "KYC stuck On Hold for 4 days even after DigiLocker upload, no clarity on which KRA holds it.",
        },
        {
          review_id: 8902,
          rating: 2,
          text: "Thought exit load only applied in the first month. App should show exact tax & load breakdown.",
        },
      ],
    },
    explainer: {
      id: 1,
      code: "CE-2026-W49-01",
      title: "Mutual Fund Exit Load Deduction on Redemption Within 1 Year",
      status: "pending_approval",
      bullets: [
        {
          text: "Most actively managed equity mutual funds charge a 1.00% exit load if redeemed within 365 days of allotment.",
          chunk_id: "hdfc-midcap:exit-load:0",
          source_id: "hdfc-midcap-kim",
          source_label: "HDFC KIM",
        },
        {
          text: "For SIP investments, each monthly installment has its own independent 1-year holding clock.",
          chunk_id: "groww-help-exit:fifo:1",
          source_id: "groww-help-exit-load",
          source_label: "Groww Help",
        },
        {
          text: "No exit load is deducted once units complete 1 year from their allotment date (per AMC KIM).",
          chunk_id: "hdfc-midcap:exit-load:1",
          source_id: "hdfc-midcap-kim",
          source_label: "HDFC KIM",
        },
        {
          text: "Exact scheme-level load percentages are disclosed in the Scheme Information Document (SID) and KIM.",
          chunk_id: "groww-help-exit:nav:2",
          source_id: "groww-help-exit-load",
          source_label: "Groww Help",
        },
      ],
      links: [
        "https://www.hdfcfund.com/kim/mid-cap-opportunities",
        "https://groww.in/help/mutual-funds/exit-load",
      ],
    },
    actions: [
      { id: 14, type: "GDOC_APPEND_PULSE", status: "awaiting_approval" },
      { id: 15, type: "GMAIL_DRAFT_PULSE", status: "awaiting_approval" },
      { id: 16, type: "GDOC_APPEND_EXPLAINER", status: "awaiting_approval" },
      { id: 17, type: "PUBLISH_CANONICAL_EXPLAINER", status: "awaiting_approval" },
    ],
  },
  {
    id: 13,
    iso_year: 2026,
    iso_week: 48,
    revision: 1,
    status: "completed",
    step: "completed",
    attention_reason: null,
    stats: {
      reviews_analysed: 298,
      short_reviews_excluded: 34,
      date_range: "23 Nov – 29 Nov 2026",
    },
    themes: [
      {
        id: 91,
        label: "KYC Status Confusion (Validated vs Registered)",
        description: "Investors unsure why KYC Registered requires fresh verification across new AMCs.",
        review_count: 104,
        rank: 1,
        is_top3: true,
      },
      {
        id: 92,
        label: "SIP Mandate Debit Timing",
        description: "Questions about auto-debit occurring 1-2 days prior to NAV allotment.",
        review_count: 79,
        rank: 2,
        is_top3: true,
      },
      {
        id: 93,
        label: "NAV Cut-Off Time (3:00 PM)",
        description: "Confusion on same-day vs next-day NAV applicability after 3:00 PM IST.",
        review_count: 58,
        rank: 3,
        is_top3: true,
      },
      {
        id: 94,
        label: "Nominee Addition Flow",
        description: "OTP timeout during eSign step for mutual fund nominee updates.",
        review_count: 35,
        rank: 4,
        is_top3: false,
      },
      {
        id: 95,
        label: "Statement Export Format",
        description: "Requests for Excel-friendly transaction summaries.",
        review_count: 22,
        rank: 5,
        is_top3: false,
      },
    ],
    repeated_questions: [
      {
        cluster_id: 481,
        canonical_text: "What is the difference between KYC Validated and KYC Registered?",
        count: 7,
      },
    ],
    confusion: {
      statement: "SEBI Mutual Fund KYC Statuses: Validated vs Registered vs On-Hold",
      theme_id: 91,
      evidence_review_ids: [8401, 8412, 8455],
    },
    pulse: {
      id: 13,
      word_count: 196,
      status: "published",
      body: `Groww Weekly Product Pulse — Week 48 (23 Nov – 29 Nov 2026)

SEBI KRA KYC status distinctions and 3:00 PM NAV cut-off clarity drove the majority of mutual fund feedback in Week 48.

Top themes (298 substantive reviews; 34 short reviews <4 words excluded)
• KYC Status Confusion (104)
• SIP Mandate Debit Timing (79)
• NAV Cut-Off Time (58)

Action ideas
1. Show KRA KYC badge (Validated / Registered / On-Hold) in Account Settings.
2. Add a 3:00 PM IST NAV cut-off helper tooltip on the order review screen.
3. Publish Canonical Explainer CE-2026-W48-02 for support reuse.`,
      actions: [
        "Show KRA KYC badge (Validated / Registered / On-Hold) in Account Settings.",
        "Add a 3:00 PM IST NAV cut-off helper tooltip on the order review screen.",
        "Publish Canonical Explainer CE-2026-W48-02 for support reuse.",
      ],
      quotes: [
        {
          review_id: 8401,
          rating: 2,
          text: "My KYC says Registered on CVL KRA but the new HDFC SIP still asked for Aadhaar re-verification.",
        },
        {
          review_id: 8412,
          rating: 2,
          text: "Placed order at 3:15 PM and received next day NAV without realizing the 3 PM cut-off applies.",
        },
        {
          review_id: 8455,
          rating: 1,
          text: "SIP amount debited on Friday evening but units showed up on Monday afternoon.",
        },
      ],
    },
    explainer: {
      id: 2,
      code: "CE-2026-W48-02",
      title: "SEBI Mutual Fund KYC Statuses: Validated vs Registered vs On-Hold",
      status: "published",
      bullets: [
        {
          text: "KYC Validated allows investing across any SEBI-registered mutual fund without re-verification.",
          source_label: "SEBI Circular",
        },
        {
          text: "KYC On-Hold indicates PAN-Aadhaar seeding or mobile/email validation is incomplete with the KRA.",
          source_label: "AMFI Guidelines",
        },
      ],
      links: ["https://investor.sebi.gov.in", "https://www.amfiindia.com/investor-corner"],
    },
    actions: [
      { id: 10, type: "GDOC_APPEND_PULSE", status: "executed" },
      { id: 11, type: "GMAIL_DRAFT_PULSE", status: "executed" },
      { id: 12, type: "GDOC_APPEND_EXPLAINER", status: "executed" },
      { id: 13, type: "PUBLISH_CANONICAL_EXPLAINER", status: "executed" },
    ],
  },
];

export const INITIAL_THEME_REVIEWS: Record<number, ThemeReviewsResponse> = {
  101: {
    total: 118,
    reviews: [
      {
        id: 8821,
        date: "2026-12-04",
        rating: 2,
        text: "Charged 1% exit load on my 7-month SIP redemption without clear warning on the confirm screen.",
        distance: 0.112,
      },
      {
        id: 8902,
        date: "2026-12-05",
        rating: 2,
        text: "Thought exit load only applied in the first month. App should show exact tax & load breakdown.",
        distance: 0.148,
      },
      {
        id: 8915,
        date: "2026-12-03",
        rating: 1,
        text: "Redeemed HDFC Mid Cap units after 10 months and still got hit with 1% exit load on recent SIP installments.",
        distance: 0.174,
      },
      {
        id: 8929,
        date: "2026-12-02",
        rating: 3,
        text: "Please highlight which SIP installments have crossed 365 days so we avoid accidental exit load.",
        distance: 0.201,
      },
    ],
  },
  102: {
    total: 89,
    reviews: [
      {
        id: 8840,
        date: "2026-12-04",
        rating: 1,
        text: "KYC stuck On Hold for 4 days even after DigiLocker upload, no clarity on which KRA holds it.",
        distance: 0.098,
      },
      {
        id: 8877,
        date: "2026-12-03",
        rating: 2,
        text: "App just says KYC On Hold without telling whether CVL or NDML needs email verification.",
        distance: 0.142,
      },
    ],
  },
  103: {
    total: 64,
    reviews: [
      {
        id: 8860,
        date: "2026-12-02",
        rating: 2,
        text: "Equity redemption initiated Tuesday morning took until Thursday evening to credit in bank account.",
        distance: 0.131,
      },
    ],
  },
  104: {
    total: 43,
    reviews: [
      {
        id: 8884,
        date: "2026-12-01",
        rating: 2,
        text: "UPI Autopay failed twice during monthly SIP setup, had to switch to netbanking e-mandate.",
        distance: 0.165,
      },
    ],
  },
  105: {
    total: 28,
    reviews: [
      {
        id: 8899,
        date: "2026-12-01",
        rating: 3,
        text: "Need a one-click ELSS statement export for tax filing proof.",
        distance: 0.189,
      },
    ],
  },
};

export const INITIAL_PENDING_ACTIONS: PendingActionItem[] = [
  {
    id: 14,
    type: "GDOC_APPEND_PULSE",
    status: "awaiting_approval",
    error: null,
    external_ref: null,
    weekly_run: { iso_year: 2026, iso_week: 49 },
    destination: {
      kind: "google_doc",
      heading: "Groww Weekly Pulse 2026",
      doc_title: "Groww Weekly Pulse 2026",
      doc_url: "https://docs.google.com/document/d/groww-weekly-pulse-2026",
    },
    payload_preview: `## Week 49 Product Pulse (30 Nov – 06 Dec 2026)
Top Themes: Exit Load Confusion (118), KYC On-Hold (89), Settlement Delays (64).
Verbatims: "Charged 1% exit load on my 7-month SIP..." (#RV-8821)
Action Ideas: 1) Redemption exit-load pill; 2) KRA name on On-Hold; 3) Publish CE-2026-W49-01.
ref: A-14`,
    payload_hash: "9f2c88b17c405a1983d76d09c41b66c8e0f3a9d5c1b8e2047a931d65f820e41a",
    validators: [
      { name: "max_words(250)", passed: true, detail: "≤250 words (218)" },
      { name: "verbatim_quotes", passed: true, detail: "3 verbatim quotes" },
      { name: "action_ideas", passed: true, detail: "3 action ideas" },
      { name: "no_pii", passed: true, detail: "PII clean" },
      { name: "links_allowlisted", passed: true, detail: "Links allowlisted" },
    ],
    approved_by: null,
  },
  {
    id: 15,
    type: "GMAIL_DRAFT_PULSE",
    status: "awaiting_approval",
    error: null,
    external_ref: null,
    weekly_run: { iso_year: 2026, iso_week: 49 },
    destination: {
      kind: "gmail_draft",
      heading: "Groww Weekly Product Pulse – Week 49",
      to: ["growth-team@groww.in"],
      subject: "Groww Weekly Product Pulse – Week 49",
    },
    payload_preview: `Hi Growth Team — Here is the Week 49 Product Pulse across 342 Play Store reviews and Support Queue clusters. Exit load confusion (118 reviews) and KRA KYC On-Hold delays (89 reviews) led user friction. Canonical Explainer CE-2026-W49-01 is ready for review.

ref: A-15`,
    payload_hash: "3c1d70a94e812f0b531c68f24d90e3a7b6120c4f8a913d2e5c7840b91f62b704",
    validators: [
      { name: "recipient_allowlisted", passed: true, detail: "Recipient allowlisted" },
      { name: "draft_only_scope", passed: true, detail: "Draft-only scope" },
      { name: "no_pii", passed: true, detail: "PII clean" },
    ],
    approved_by: null,
  },
  {
    id: 16,
    type: "GDOC_APPEND_EXPLAINER",
    status: "awaiting_approval",
    error: null,
    external_ref: null,
    weekly_run: { iso_year: 2026, iso_week: 49 },
    destination: {
      kind: "google_doc",
      heading: "Groww Weekly Pulse 2026",
      doc_title: "Groww Weekly Pulse 2026",
      doc_url: "https://docs.google.com/document/d/groww-weekly-pulse-2026",
    },
    payload_preview: `## Canonical Explainer CE-2026-W49-01: Mutual Fund Exit Load Deduction
• Most actively managed equity mutual funds charge a 1.00% exit load if redeemed within 365 days of allotment.
• For SIP investments, each monthly installment has its own independent 1-year holding clock.
• No exit load is deducted once units complete 1 year from their allotment date (per AMC KIM).
Sources: https://www.hdfcfund.com/kim/mid-cap-opportunities | https://groww.in/help/mutual-funds/exit-load
ref: A-16`,
    payload_hash: "4a8b91e23c704d56f82a10c93e5d74b1a6092c3e8f417d5a902b3c6e184f11c9",
    validators: [
      { name: "max_bullets(6)", passed: true, detail: "4 / 6 bullets" },
      { name: "official_sources(2)", passed: true, detail: "2 official links" },
      { name: "no_pii", passed: true, detail: "PII clean" },
      { name: "ref_marker", passed: true, detail: "ref: A-16" },
    ],
    approved_by: null,
  },
  {
    id: 17,
    type: "PUBLISH_CANONICAL_EXPLAINER",
    status: "awaiting_approval",
    error: null,
    external_ref: null,
    weekly_run: { iso_year: 2026, iso_week: 49 },
    destination: {
      kind: "internal",
      heading: "CE-2026-W49-01 · canonical_explainers",
    },
    payload_preview: `Publish CE-2026-W49-01 to Canonical Explainers store for zero-corpus-call Agentic RAG reuse.
Title: Mutual Fund Exit Load Deduction on Redemption Within 1 Year
Bullets: 4 verified factual bullets (non-volatile sources only)
Links: hdfcfund.com/kim/mid-cap-opportunities, groww.in/help/mutual-funds/exit-load`,
    payload_hash: "7d3e52c81a904f16b28c45d07e91a3f6c8204b5e1d739a6f04c28e5b193a82f0",
    validators: [
      { name: "non_volatile_only", passed: true, detail: "Stable chunks only" },
      { name: "no_pii", passed: true, detail: "PII clean" },
      { name: "payload_hash_matches", passed: true, detail: "SHA-256 verified" },
    ],
    approved_by: null,
  },
  {
    id: 10,
    type: "GDOC_APPEND_PULSE",
    status: "executed",
    error: null,
    external_ref: "gdoc-rev-2026-w48-01",
    weekly_run: { iso_year: 2026, iso_week: 48 },
    destination: {
      kind: "google_doc",
      heading: "Groww Weekly Pulse 2026",
      doc_title: "Groww Weekly Pulse 2026",
    },
    payload_preview: `## Week 48 Product Pulse (23 Nov – 29 Nov 2026)\nTop Themes: KYC Status Confusion (104), SIP Mandate Timing (79), NAV Cut-Off (58).\nref: A-10`,
    payload_hash: "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f809",
    validators: [{ name: "payload_hash_matches", passed: true, detail: "Verified" }],
    approved_by: "priya.sharma@groww.in",
  },
  {
    id: 9,
    type: "GMAIL_DRAFT_PULSE",
    status: "rejected",
    error: null,
    external_ref: null,
    weekly_run: { iso_year: 2026, iso_week: 47 },
    destination: {
      kind: "gmail_draft",
      heading: "Groww Weekly Product Pulse – Week 47",
      to: ["growth-team@groww.in"],
      subject: "Groww Weekly Product Pulse – Week 47",
    },
    payload_preview: `Superseded Week 47 draft.\nref: A-9`,
    payload_hash: "9b8a7c6d5e4f302192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f811",
    validators: [{ name: "no_pii", passed: true, detail: "PII clean" }],
    approved_by: null,
  },
];

export const INITIAL_EXPLAINERS: CanonicalExplainer[] = [
  {
    id: 1,
    code: "CE-2026-W49-01",
    title: "Mutual Fund Exit Load Deduction on Redemption Within 1 Year",
    status: "published",
    published_at: "2026-12-02T10:00:00Z",
    times_reused: 29,
    bullets: [
      {
        text: "HDFC Mid-Cap Opportunities Fund levies a 1.00% exit load if redeemed or switched out within 1 year from allotment.",
        chunk_id: "hdfc-midcap:exit-load:0",
        source_id: "hdfc-midcap-kim",
        source_label: "HDFC KIM",
      },
      {
        text: "Redemptions made after 1 year from the allotment date carry Nil (0%) exit load.",
        chunk_id: "hdfc-midcap:exit-load:1",
        source_id: "hdfc-midcap-kim",
        source_label: "HDFC KIM",
      },
      {
        text: "For SIPs, each monthly installment is evaluated independently on a First-In, First-Out (FIFO) basis.",
        chunk_id: "groww-help-exit:fifo:0",
        source_id: "groww-help-exit-load",
        source_label: "Groww Help",
      },
      {
        text: "Exit load is deducted directly from the applicable NAV at the time of unit redemption.",
        chunk_id: "groww-help-exit:nav:1",
        source_id: "groww-help-exit-load",
        source_label: "Groww Help",
      },
    ],
    links: [
      "https://www.hdfcfund.com/kim/mid-cap-opportunities",
      "https://groww.in/help/mutual-funds/exit-load",
    ],
    recent_usages: [
      { question_id: 42, question_text: "HDFC midcap exit load if sold in 6 months?", similarity: 0.91 },
      { question_id: 37, question_text: "Exit load on SIP units redeemed after 8 months?", similarity: 0.89 },
      { question_id: 35, question_text: "Will 1% exit load apply on switch-out within 1 year?", similarity: 0.88 },
    ],
  },
  {
    id: 2,
    code: "CE-2026-W48-02",
    title: "SEBI Mutual Fund KYC Statuses: Validated vs Registered vs On-Hold",
    status: "published",
    published_at: "2026-11-25T10:00:00Z",
    times_reused: 18,
    bullets: [
      {
        text: "KYC Validated allows investing across any SEBI-registered mutual fund without re-verification.",
        source_label: "SEBI Circular",
      },
      {
        text: "KYC On-Hold indicates PAN-Aadhaar seeding or mobile/email validation is incomplete with the KRA.",
        source_label: "AMFI Guidelines",
      },
    ],
    links: ["https://investor.sebi.gov.in", "https://www.amfiindia.com/investor-corner"],
    recent_usages: [
      { question_id: 31, question_text: "Why is my KYC showing On-Hold on KRA?", similarity: 0.93 },
      { question_id: 28, question_text: "Difference between KYC Validated and Registered?", similarity: 0.90 },
    ],
  },
  {
    id: 3,
    code: "CE-2026-W47-01",
    title: "Mutual Fund 3:00 PM IST NAV Cut-Off Timings",
    status: "published",
    published_at: "2026-11-18T10:00:00Z",
    times_reused: 11,
    bullets: [
      {
        text: "For equity and debt schemes (other than liquid/overnight), same-day NAV applies when both order and funds reach the AMC before 3:00 PM IST.",
        source_label: "SEBI Guidelines",
      },
      {
        text: "Orders placed or funded after 3:00 PM IST on a business day receive the next business day's closing NAV.",
        source_label: "Groww Help",
      },
    ],
    links: ["https://investor.sebi.gov.in", "https://groww.in/help/mutual-funds/kyc"],
    recent_usages: [],
  },
  {
    id: 4,
    code: "CE-2026-W49-02",
    title: "Equity Mutual Fund Redemption Settlement Timelines (T+2 / T+3)",
    status: "pending_approval",
    published_at: null,
    times_reused: 0,
    bullets: [
      {
        text: "Domestic equity mutual fund redemptions typically credit within 2 to 3 business days after the transaction date.",
        source_label: "AMFI Guidelines",
      },
      {
        text: "Non-business days (weekends and market holidays) are excluded from the settlement window.",
        source_label: "Groww Help",
      },
    ],
    links: ["https://www.amfiindia.com/investor-corner", "https://groww.in/help/mutual-funds/exit-load"],
    recent_usages: [],
  },
  {
    id: 5,
    code: "CE-2026-W45-01",
    title: "Equity LTCG Tax Exemption Limit & Holding Period",
    status: "retired",
    published_at: "2026-11-04T10:00:00Z",
    times_reused: 14,
    retired_reason: "Auto-Retired: Source document hash changed on 28 Nov 2026",
    bullets: [
      {
        text: "Units of equity-oriented mutual funds held for more than 12 months qualify for Long-Term Capital Gains.",
        source_label: "AMFI Guidelines",
      },
    ],
    links: ["https://www.amfiindia.com/investor-corner", "https://investor.sebi.gov.in"],
    recent_usages: [],
  },
  {
    id: 6,
    code: "CE-2026-W44-01",
    title: "Exit Load Rules for Equity Schemes (v1)",
    status: "superseded",
    published_at: "2026-10-28T10:00:00Z",
    times_reused: 9,
    bullets: [
      {
        text: "Superseded by CE-2026-W49-01 with updated SIP FIFO allotment explanation.",
        source_label: "HDFC KIM",
      },
    ],
    links: ["https://www.hdfcfund.com/kim/mid-cap-opportunities", "https://groww.in/help/mutual-funds/exit-load"],
    recent_usages: [],
  },
];

export const INITIAL_SOURCES: SourceItem[] = [
  {
    id: "hdfc-large-cap",
    title: "HDFC Large Cap Fund KIM",
    url: "https://www.hdfcfund.com/kim/large-cap",
    publisher: "AMC",
    kind: "corpus",
    volatility: "mixed",
    m1_status: "confirmed",
    refresh_mode: "manual",
    last_checked_at: "2026-12-06T02:00:00+05:30",
    status: "active",
    chunk_count: 42,
    content_hash: "sha256:9b12f0c3a41e",
  },
  {
    id: "hdfc-midcap-kim",
    title: "HDFC Mid-Cap Opportunities Fund KIM",
    url: "https://www.hdfcfund.com/kim/mid-cap-opportunities",
    publisher: "AMC",
    kind: "corpus",
    volatility: "mixed",
    m1_status: "confirmed",
    refresh_mode: "manual",
    last_checked_at: "2026-12-06T02:00:00+05:30",
    status: "active",
    chunk_count: 48,
    content_hash: "sha256:4e91a2c88b7f",
  },
  {
    id: "hdfc-small-cap",
    title: "HDFC Small Cap Fund KIM",
    url: "https://www.hdfcfund.com/kim/small-cap",
    publisher: "AMC",
    kind: "corpus",
    volatility: "mixed",
    m1_status: "confirmed",
    refresh_mode: "manual",
    last_checked_at: "2026-12-06T02:00:00+05:30",
    status: "active",
    chunk_count: 39,
    content_hash: "sha256:7c22a1f4d902",
  },
  {
    id: "hdfc-flexi-cap",
    title: "HDFC Flexi Cap Fund KIM",
    url: "https://www.hdfcfund.com/kim/flexi-cap",
    publisher: "AMC",
    kind: "corpus",
    volatility: "mixed",
    m1_status: "confirmed",
    refresh_mode: "manual",
    last_checked_at: "2026-10-25T02:00:00+05:30",
    status: "active",
    chunk_count: 44,
    content_hash: "sha256:2d84e901a3b1",
  },
  {
    id: "hdfc-large-mid-cap",
    title: "HDFC Large & Mid Cap Fund KIM",
    url: "https://www.hdfcfund.com/kim/large-mid-cap",
    publisher: "AMC",
    kind: "corpus",
    volatility: "mixed",
    m1_status: "confirmed",
    refresh_mode: "manual",
    last_checked_at: "2026-12-06T02:00:00+05:30",
    status: "active",
    chunk_count: 41,
    content_hash: "sha256:5e31c7b901f2",
  },
  {
    id: "amfi-investor-corner",
    title: "AMFI Investor Corner",
    url: "https://www.amfiindia.com/investor-corner",
    publisher: "AMFI",
    kind: "educational",
    volatility: "stable",
    m1_status: "confirmed",
    refresh_mode: "auto",
    last_checked_at: "2026-12-06T02:00:00+05:30",
    status: "active",
    chunk_count: 112,
    content_hash: "sha256:1f94b6a2c881",
  },
  {
    id: "amfi-nav-all",
    title: "AMFI Daily NAVAll.txt",
    url: "https://www.amfiindia.com/spages/NAVAll.txt",
    publisher: "AMFI",
    kind: "corpus",
    volatility: "volatile",
    m1_status: "confirmed",
    refresh_mode: "auto",
    last_checked_at: "2026-12-06T02:00:00+05:30",
    status: "fetch_failed",
    chunk_count: 184,
    content_hash: "sha256:88a1c3f0d214",
  },
  {
    id: "sebi-investor-portal",
    title: "SEBI Investor Portal",
    url: "https://investor.sebi.gov.in",
    publisher: "SEBI",
    kind: "educational",
    volatility: "stable",
    m1_status: "confirmed",
    refresh_mode: "auto",
    last_checked_at: "2026-12-06T02:00:00+05:30",
    status: "active",
    chunk_count: 67,
    content_hash: "sha256:3c90e4a1f522",
  },
  {
    id: "groww-help-kyc",
    title: "Groww Help — KYC & KRA",
    url: "https://groww.in/help/mutual-funds/kyc",
    publisher: "GROWW",
    kind: "corpus",
    volatility: "stable",
    m1_status: "confirmed",
    refresh_mode: "auto",
    last_checked_at: "2026-12-06T02:00:00+05:30",
    status: "active",
    chunk_count: 28,
    content_hash: "sha256:6b72d1e9a403",
  },
  {
    id: "groww-help-exit-load",
    title: "Groww Help — Exit Load & Redemption",
    url: "https://groww.in/help/mutual-funds/exit-load",
    publisher: "GROWW",
    kind: "corpus",
    volatility: "stable",
    m1_status: "confirmed",
    refresh_mode: "auto",
    last_checked_at: "2026-12-06T02:00:00+05:30",
    status: "active",
    chunk_count: 31,
    content_hash: "sha256:9a45f8c1e207",
  },
];

export const INITIAL_CLAIMS_BY_DRAFT: Record<number, ClaimEvidence[]> = {
  42: [
    {
      id: 1001,
      text: "HDFC Mid-Cap Opportunities Fund charges an exit load of 1.00% if redeemed within 1 year of allotment.",
      chunk_id: "hdfc-midcap:exit-load:0",
      chunk_text:
        "In respect of each purchase / switch-in of Units, an Exit Load of 1.00% is payable if Units are redeemed / switched-out within 1 year from the date of allotment. No Exit Load is payable after 1 year.",
      source_url: "https://www.hdfcfund.com/kim/mid-cap-opportunities",
      source_title: "HDFC Mid-Cap Opportunities Fund KIM",
      as_of: "2026-12-05",
      section: "Section IV · Load Structure",
      publisher: "HDFC AMC",
      content_hash: "sha256:4e91a2c8...",
      last_checked_at: "2026-12-06",
    },
  ],
  40: [
    {
      id: 1002,
      text: "SEBI regulations require completing mutual fund KYC verification linked to your PAN before initiating a SIP.",
      chunk_id: "groww-help-kyc:eligibility:0",
      chunk_text:
        "As per SEBI guidelines, every mutual fund investor must complete PAN-linked KYC verification with a SEBI-registered KRA before starting a SIP or lump-sum investment.",
      source_url: "https://groww.in/help/mutual-funds/kyc",
      source_title: "Groww Help — KYC & KRA",
      as_of: null,
      section: "KYC Requirements",
      publisher: "Groww Help",
      content_hash: "sha256:6b72d1e9...",
      last_checked_at: "2026-12-06",
    },
  ],
  39: [
    {
      id: 1003,
      text: "HDFC Flexi Cap Fund permits a minimum SIP investment of ₹100 per installment.",
      chunk_id: "hdfc-flexi:min-investment:2",
      chunk_text:
        "Minimum Application Amount (SIP): ₹100 per installment and in multiples of ₹1 thereafter for Daily, Weekly, and Monthly SIP frequencies.",
      source_url: "https://www.hdfcfund.com/kim/flexi-cap",
      source_title: "HDFC Flexi Cap Fund KIM",
      as_of: "2026-12-01",
      section: "Minimum Investment",
      publisher: "HDFC AMC",
      content_hash: "sha256:2d84e901...",
      last_checked_at: "2026-10-25",
    },
  ],
};

export function toRunSummary(run: WeeklyRunDetail): WeeklyRunSummary {
  return {
    id: run.id,
    iso_year: run.iso_year,
    iso_week: run.iso_week,
    revision: run.revision,
    status: run.status,
    step: run.step,
    attention_reason: run.attention_reason,
    stats: run.stats,
  };
}

export function computeDemoMetrics(
  queue: QueueItem[],
  actions: PendingActionItem[],
  runs: WeeklyRunDetail[]
): MetricsResponse {
  const drafts: Record<string, number> = {};
  for (const item of queue) {
    if (item.draft) {
      drafts[item.draft.status] = (drafts[item.draft.status] || 0) + 1;
    }
  }
  const actionCounts: Record<string, number> = {};
  for (const a of actions) {
    actionCounts[a.status] = (actionCounts[a.status] || 0) + 1;
  }
  const latest = runs[0] ?? null;
  return {
    jobs: {
      queued: queue.filter((q) => !q.draft).length,
      completed: queue.filter((q) => Boolean(q.draft)).length,
    },
    drafts,
    actions: actionCounts,
    last_weekly_run: latest
      ? { iso_year: latest.iso_year, iso_week: latest.iso_week, status: latest.status }
      : null,
  };
}
