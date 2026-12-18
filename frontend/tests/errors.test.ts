import { describe, expect, it } from "vitest";
import { ApiError } from "@/lib/errors";

describe("ApiError", () => {
  it("uses a string detail as the message", () => {
    const e = new ApiError(409, { detail: "draft already decided" });
    expect(e.status).toBe(409);
    expect(e.message).toBe("draft already decided");
  });

  it("joins FastAPI validation messages", () => {
    const e = new ApiError(422, { detail: [{ msg: "too short" }, { msg: "bad type" }] });
    expect(e.message).toBe("too short; bad type");
  });

  it("falls back to the status when there is no detail", () => {
    expect(new ApiError(500, {}).message).toBe("Request failed (500)");
  });
});
