import { describe, expect, it } from "vitest";
import { demo } from "@/lib/demoBackend";

describe("demo backend", () => {
  it("masks PII in a submitted question and flags advice requests", async () => {
    const { id, pii_redacted } = await demo.submitQuestion("My PAN is ABCDE1234F, which fund is better?");
    expect(pii_redacted).toBe(true);
    const item = (await demo.fetchAllQueueItems()).find((q) => q.question.id === id)!;
    expect(item.question.text).not.toContain("ABCDE1234F");
    expect(item.draft?.status).toBe("flagged");
  });

  it("refuses PII in a draft edit and double decisions", async () => {
    const { id } = await demo.submitQuestion("What is the minimum SIP amount?");
    await expect(demo.editDraft(id, "email me at a@example.com")).rejects.toMatchObject({ status: 422 });
    await demo.approveDraft(id);
    await expect(demo.approveDraft(id)).rejects.toMatchObject({ status: 409 });
  });
});
