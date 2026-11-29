/*
  Sign-in with Google or GitHub (Auth.js). RegLens stores no passwords.

  On sign-in the user is created/looked up in the RegLens API, and the session token keeps
  their RegLens user id and current organisation. Each provider is enabled only when its keys
  are set (AUTH_GOOGLE_ID/SECRET, AUTH_GITHUB_ID/SECRET), so the app runs before you've set
  up both.
*/
import NextAuth from "next-auth";
import { connection } from "next/server";
import GitHub from "next-auth/providers/github";
import Google from "next-auth/providers/google";

import { api } from "@/lib/api";
import type { Me } from "@/lib/types";

export const providers = [
  ...(process.env.AUTH_GOOGLE_ID ? [{ id: "google", name: "Google" }] : []),
  ...(process.env.AUTH_GITHUB_ID ? [{ id: "github", name: "GitHub" }] : []),
];

declare module "next-auth" {
  interface Session {
    uid?: string;
    org?: string | null;
  }
}

export const { handlers, auth, signIn, signOut, unstable_update } = NextAuth({
  providers: [
    ...(process.env.AUTH_GOOGLE_ID ? [Google] : []),
    ...(process.env.AUTH_GITHUB_ID ? [GitHub] : []),
  ],
  session: { strategy: "jwt", maxAge: 60 * 60 * 24 * 14 },
  pages: { signIn: "/signin" },
  callbacks: {
    async jwt({ token, user, trigger, session }) {
      if (user?.email) {
        const me = await api<Me>("/internal/users/sync", {
          method: "POST",
          body: { email: user.email, name: user.name ?? null },
          caller: "system",
        });
        token.uid = me.user_id;
        token.org = me.organisations[0]?.org_id ?? null;
      }
      // Switching organisation: the API re-checks membership on every request anyway.
      if (trigger === "update" && session && "org" in session) {
        token.org = (session as { org: string | null }).org;
      }
      return token;
    },
    async session({ session, token }) {
      session.uid = token.uid as string | undefined;
      session.org = (token.org as string | null | undefined) ?? null;
      return session;
    },
  },
});

/**
 * Read the session at request time. With cacheComponents, Auth.js would otherwise run
 * (and use crypto.getRandomValues) during prerendering, which Next.js rejects. Always use
 * this instead of calling auth() directly in components.
 */
export async function getSession() {
  await connection();
  return auth();
}

/** The API caller for the current session (null when signed out). */
export async function currentCaller() {
  const session = await getSession();
  return session?.uid ? { uid: session.uid, org: session.org ?? null } : null;
}
