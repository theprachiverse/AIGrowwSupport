import { afterEach, describe, expect, it, vi } from "vitest";
import { jwtCallback, refreshGoogleToken } from "@/lib/auth";

const NOW = 1_800_000_000;
const reply = (body: object, ok = true) => ({ ok, json: async () => body }) as unknown as Response;

afterEach(() => vi.useRealTimers());

describe("Google token refresh", () => {
  it("stores the id token, refresh token and expiry at sign-in", async () => {
    const t = await jwtCallback({
      token: {},
      account: { id_token: "id1", refresh_token: "r1", expires_at: NOW + 3600 },
    });
    expect(t).toMatchObject({ idToken: "id1", refreshToken: "r1", expiresAt: NOW + 3600 });
  });

  it("keeps a token that is still valid and does not call Google", async () => {
    vi.useFakeTimers().setSystemTime(NOW * 1000);
    const token = { idToken: "id1", refreshToken: "r1", expiresAt: NOW + 3600 };
    expect(await jwtCallback({ token })).toBe(token);
  });

  it("exchanges the refresh token once the id token is about to expire", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(reply({ id_token: "id2", expires_in: 3600 }));
    vi.useFakeTimers().setSystemTime(NOW * 1000);
    const out = await refreshGoogleToken({ idToken: "id1", refreshToken: "r1", expiresAt: NOW - 5 }, fetchImpl);
    expect(out).toMatchObject({ idToken: "id2", refreshToken: "r1", expiresAt: NOW + 3600 });
    expect(out.error).toBeUndefined();
    const body = String((fetchImpl.mock.calls[0][1] as RequestInit).body);
    expect(body).toContain("grant_type=refresh_token");
  });

  it("flags the session when Google rejects the refresh or none exists", async () => {
    const rejected = await refreshGoogleToken({ refreshToken: "r1" }, vi.fn().mockResolvedValue(reply({}, false)));
    expect(rejected.error).toBe("RefreshTokenError");
    expect((await refreshGoogleToken({ idToken: "x" })).error).toBe("RefreshTokenError");
  });
});
