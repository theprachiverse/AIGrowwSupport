import type { NextAuthOptions } from "next-auth";
import GoogleProvider from "next-auth/providers/google";

declare module "next-auth" {
  interface Session {
    idToken?: string;
    user: {
      name?: string | null;
      email?: string | null;
      image?: string | null;
      role?: "approver" | "support";
    };
  }
}

declare module "next-auth/jwt" {
  interface JWT {
    idToken?: string;
  }
}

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
        params: {
          scope: "openid email profile",
          prompt: "select_account",
        },
      },
    }),
  ];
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
    async jwt({ token, account }) {
      if (account?.id_token) {
        token.idToken = account.id_token;
      }
      return token;
    },
    async session({ session, token }) {
      session.idToken = token.idToken;
      return session;
    },
  },
};
