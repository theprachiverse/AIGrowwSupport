import { describe, expect, it } from "vitest";
import { countSentences, detectClientPii, redactClientPreview } from "@/lib/pii";

describe("client PII hints", () => {
  it("finds and redacts PAN, phone and email", () => {
    const text = "PAN ABCDE1234F, call 9876543210 or mail a.b@example.com";
    expect(detectClientPii(text).map((m) => m.kind).sort()).toEqual(["EMAIL", "PAN", "PHONE"]);
    const { text: out, redactedKinds } = redactClientPreview(text);
    expect(out).not.toMatch(/ABCDE1234F|9876543210|example\.com/);
    expect(redactedKinds).toContain("PAN");
  });

  it("leaves ordinary questions alone", () => {
    const q = "What is the exit load of a mid cap fund after 1.00 years?";
    expect(detectClientPii(q)).toEqual([]);
    expect(redactClientPreview(q).text).toBe(q);
  });

  it("does not count the decimal point in 1.00% as a sentence end", () => {
    expect(countSentences("Exit load is 1.00% within a year. None after that.")).toBe(2);
  });
});
