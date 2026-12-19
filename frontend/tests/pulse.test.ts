import { describe, expect, it } from "vitest";
import { formatRunStatus, parseWeekParam, repeatedQuestions, runTone, weekCode } from "@/lib/pulse";

describe("pulse helpers", () => {
  it("round-trips week codes", () => {
    expect(weekCode(2026, 5)).toBe("2026-W05");
    expect(parseWeekParam("2026-W05")).toEqual({ iso_year: 2026, iso_week: 5 });
    expect(parseWeekParam("nonsense")).toBeNull();
  });

  it("maps run status to a tone and a label", () => {
    expect(runTone("completed")).toBe("ok");
    expect(runTone("needs_attention")).toBe("bad");
    expect(runTone("awaiting_approval")).toBe("pending");
    expect(formatRunStatus("needs_attention")).toBe("Needs Attention");
  });

  it("uses the structured repeated questions and never parses prose", () => {
    expect(repeatedQuestions({ repeated_questions: undefined })).toEqual([]);
    const rq = [{ cluster_id: 1, canonical_text: "What is exit load?", count: 4 }];
    expect(repeatedQuestions({ repeated_questions: rq })).toEqual(rq);
  });
});

import { actionStatusTone, approvalSummary, explainerResolution, isoWeekRange, runPeriod } from "@/lib/pulse";

describe("approval summary", () => {
  const a = (status: string, type = "GDOC_APPEND_PULSE") => ({ id: 1, type, status });

  it("reports pending work first, then outcomes", () => {
    expect(approvalSummary([])).toMatchObject({ tone: "neutral", label: "No actions yet" });
    expect(approvalSummary([a("awaiting_approval"), a("executed"), a("awaiting_approval")])).toMatchObject({
      awaiting: 2,
      tone: "warn",
      label: "2 of 3 awaiting approval",
    });
    expect(approvalSummary([a("executed"), a("executed")])).toMatchObject({ tone: "ok", label: "All 2 actions executed" });
    expect(approvalSummary([a("rejected")])).toMatchObject({ tone: "bad", label: "All actions rejected" });
    expect(approvalSummary([a("executed"), a("needs_verification")])).toMatchObject({
      tone: "warn",
      label: "1 of 2 need follow-up",
    });
  });

  it("tones action statuses", () => {
    expect(actionStatusTone("executed")).toBe("ok");
    expect(actionStatusTone("rejected")).toBe("bad");
    expect(actionStatusTone("awaiting_approval")).toBe("warn");
  });

  it("reads explainer resolution from the run", () => {
    const ex = { id: 1, code: "CE-1", title: "t", bullets: [], links: [], status: "pending_approval" };
    expect(explainerResolution({ explainer: null, actions: [] }).label).toBe("No explainer drafted");
    expect(explainerResolution({ explainer: ex, actions: [a("awaiting_approval", "PUBLISH_CANONICAL_EXPLAINER")] }).tone).toBe("warn");
    expect(explainerResolution({ explainer: ex, actions: [a("executed", "PUBLISH_CANONICAL_EXPLAINER")] }).tone).toBe("ok");
    expect(explainerResolution({ explainer: ex, actions: [a("rejected", "PUBLISH_CANONICAL_EXPLAINER")] }).tone).toBe("bad");
  });
});

describe("period", () => {
  it("computes the Monday–Sunday range of an ISO week", () => {
    expect(isoWeekRange(2026, 49)).toBe("30 Nov – 6 Dec 2026");
    expect(isoWeekRange(2026, 1)).toBe("29 Dec – 4 Jan 2026");
  });

  it("prefers the run's own date range", () => {
    expect(runPeriod({ iso_year: 2026, iso_week: 49, stats: { date_range: "30 Nov – 06 Dec 2026" } })).toBe("30 Nov – 06 Dec 2026");
    expect(runPeriod({ iso_year: 2026, iso_week: 49, stats: {} })).toBe("30 Nov – 6 Dec 2026");
  });
});

import { defaultPulseWeek, isoWeekOf, previousIsoWeek } from "@/lib/pulse";

describe("default pulse week", () => {
  it("computes ISO weeks across year boundaries", () => {
    expect(isoWeekOf(new Date("2026-12-19T10:00:00Z"))).toEqual({ iso_year: 2026, iso_week: 51 });
    expect(isoWeekOf(new Date("2021-01-03T00:00:00Z"))).toEqual({ iso_year: 2020, iso_week: 53 });
    expect(isoWeekOf(new Date("2024-12-30T00:00:00Z"))).toEqual({ iso_year: 2025, iso_week: 1 });
  });
  it("opens the newest run, else last week, never a fixed week", () => {
    const now = new Date("2026-12-19T10:00:00Z");
    expect(previousIsoWeek(now)).toEqual({ iso_year: 2026, iso_week: 50 });
    expect(defaultPulseWeek([], now)).toBe("2026-W50");
    expect(defaultPulseWeek([{ id: 3, iso_year: 2026, iso_week: 48 }, { id: 9, iso_year: 2026, iso_week: 40 }], now)).toBe("2026-W40");
  });
});
