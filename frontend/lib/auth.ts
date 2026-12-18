import type { NextAuthOptions } from "next-auth";
import type { JWT } from "next-auth/jwt";
import GoogleProvider from "next-auth/providers/google";

declare module "next-auth" {
  interface Session {
    idToken?: string;
    /** Set when the Google token could not be refreshed: the user has to sign in again. */
    error?: "RefreshTokenError";
    user: {
      name?: string | null;
      email?: string | null;
      image?: string | null;
    };
  }
}

declare module "next-auth/jwt" {
  interface JWT {
    idToken?: string;
    refreshToken?: string;
    /** Unix seconds at which `idToken` stops being accepted. */
    expiresAt?: number;
    error?: "RefreshTokenError";
  }
}

const GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token";
const REFRESH_MARGIN_SECONDS = 60;

function getGoogleProviders() {
  const clientId = process.env.GOOGLE_CLIENT_ID;
  const clientSecret = process.env.GOOGLE_CLIENT_SECRET;
  if (!clientId || !clientSecret) {
    return [];
  }
  return [
    GoogleProvider({
      clientId,
      clientSecret,
      authorization: {
        // offline + consent: Google only returns a refresh token on the first consent, and the ID token (what the
        // API verifies) expires after about an hour, so without one every session would die hourly.
        params: { scope: "openid email profile", prompt: "consent select_account", access_type: "offline" },
      },
    }),
  ];
}

/** Exchange the refresh token for a new ID token. Exported for tests (fetch is injectable). */
export async function refreshGoogleToken(token: JWT, fetchImpl: typeof fetch = fetch): Promise<JWT> {
  if (!token.refreshToken) return { ...token, error: "RefreshTokenError" };
  try {
    const res = await fetchImpl(GOOGLE_TOKEN_URL, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        client_id: process.env.GOOGLE_CLIENT_ID ?? "",
        client_secret: process.env.GOOGLE_CLIENT_SECRET ?? "",
        grant_type: "refresh_token",
        refresh_token: token.refreshToken,
      }),
    });
    const data = (await res.json()) as { id_token?: string; expires_in?: number; refresh_token?: string };
    if (!res.ok || !data.id_token) throw new Error("refresh rejected");
    return {
      ...token,
      idToken: data.id_token,
      expiresAt: Math.floor(Date.now() / 1000) + (data.expires_in ?? 3600),
      refreshToken: data.refresh_token ?? token.refreshToken, // Google usually keeps the old one valid
      error: undefined,
    };
  } catch {
    return { ...token, error: "RefreshTokenError" };
  }
}

export async function jwtCallback({ token, account }: { token: JWT; account?: { id_token?: string; refresh_token?: string; expires_at?: number } | null }) {
  if (account?.id_token) {
    return {
      ...token,
      idToken: account.id_token,
      refreshToken: account.refresh_token,
      expiresAt: account.expires_at ?? Math.floor(Date.now() / 1000) + 3600,
      error: undefined,
    };
  }
  if (token.expiresAt && Date.now() / 1000 < token.expiresAt - REFRESH_MARGIN_SECONDS) return token;
  if (!token.idToken) return token;
  return refreshGoogleToken(token);
}

export const authOptions: NextAuthOptions = {
  providers: getGoogleProviders(),
  // A known fallback secret in production would let anyone forge a session cookie, so only development gets one.
  secret:
    process.env.NEXTAUTH_SECRET ||
    (process.env.NODE_ENV === "production" && process.env.NEXT_PHASE !== "phase-production-build"
      ? (() => {
          throw new Error("NEXTAUTH_SECRET must be set in production");
        })()
      : "growwai-local-dev-secret-change-in-prod"),
  callbacks: {
    jwt: jwtCallback,
    async session({ session, token }) {
      session.idToken = token.error ? undefined : token.idToken;
      session.error = token.error;
      return session;
    },
  },
};
