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
