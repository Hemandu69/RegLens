import type { Metadata } from "next";
import { Suspense } from "react";

import { providers, signIn } from "@/auth";
import { Rosette } from "@/components/Guilloche";
import { LensMascot } from "@/components/Illustrations";

export const metadata: Metadata = { title: "Sign in" };

const ICONS: Record<string, React.ReactNode> = {
  google: (
    <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true">
      <path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.4h6.5a5.6 5.6 0 0 1-2.4 3.6v3h3.9c2.3-2.1 3.5-5.2 3.5-8.7z" />
      <path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-2.9l-3.9-3a7.2 7.2 0 0 1-10.8-3.8h-4v3.1A12 12 0 0 0 12 24z" />
      <path fill="#FBBC05" d="M5.3 14.3a7.2 7.2 0 0 1 0-4.6V6.6h-4a12 12 0 0 0 0 10.8z" />
      <path fill="#EA4335" d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.3 6.6l4 3.1A7.2 7.2 0 0 1 12 4.8z" />
    </svg>
  ),
  github: (
    <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true">
      <path
        fill="currentColor"
        d="M12 .5a12 12 0 0 0-3.8 23.4c.6.1.8-.3.8-.6v-2.2c-3.3.7-4-1.4-4-1.4-.6-1.4-1.4-1.8-1.4-1.8-1-.7.1-.7.1-.7 1.2.1 1.8 1.2 1.8 1.2 1 1.8 2.8 1.3 3.5 1 .1-.8.4-1.3.7-1.6-2.7-.3-5.5-1.3-5.5-6 0-1.2.5-2.3 1.2-3.1-.1-.3-.5-1.5.1-3.2 0 0 1-.3 3.3 1.2a11.5 11.5 0 0 1 6 0C17.3 4.7 18.3 5 18.3 5c.6 1.7.2 2.9.1 3.2.8.8 1.2 1.9 1.2 3.1 0 4.6-2.8 5.6-5.5 5.9.4.4.8 1.1.8 2.2v3.3c0 .3.2.7.8.6A12 12 0 0 0 12 .5z"
      />
    </svg>
  ),
};

const CODE = /^[A-Za-z0-9_-]{6,64}$/;

export default function SignInPage({ searchParams }: PageProps<"/signin">) {
  return (
    <div className="relative mx-auto max-w-6xl overflow-hidden px-5 pt-8 sm:px-8">
      <div className="pointer-events-none absolute right-0 top-4 hidden w-[28rem] opacity-70 md:block lg:right-8" aria-hidden="true">
        <Rosette />
      </div>
      <div className="relative max-w-md rounded-2xl border border-ink/10 bg-sheet p-8 shadow-[0_30px_60px_-40px_rgb(30_42_58/0.45)]">
        <LensMascot mood="curious" className="h-20 w-20" />
        <h1 className="mt-4 text-3xl font-extrabold tracking-[-0.02em]">Sign in to RegLens</h1>
        <p className="mt-3 leading-relaxed text-ink-soft">
          Signing in keeps your team&rsquo;s questions together in one organisation, private to
          its members. You can ask questions without signing in.
        </p>
        <div className="mt-7 space-y-3">
          {providers.length === 0 && (
            <p className="redtape-edge rounded-r-lg px-4 py-3 text-[0.92rem]">
              Sign-in isn&rsquo;t set up yet. Add Google or GitHub keys to <code>web/.env.local</code>{" "}
              (see the README).
            </p>
          )}
          <Suspense fallback={<Buttons next="/org" />}>
            <ButtonsFor searchParams={searchParams} />
          </Suspense>
        </div>
        <p className="mt-6 text-[0.82rem] leading-relaxed text-ink-faint">
          RegLens receives your name and email from {providers.map((p) => p.name).join(" or ") || "the provider"} and
          stores no password.
        </p>
      </div>
    </div>
  );
}

/** Coming from an invitation link: return to /org with the code filled in. */
async function ButtonsFor({ searchParams }: Pick<PageProps<"/signin">, "searchParams">) {
  const sp = await searchParams;
  const code = typeof sp.code === "string" && CODE.test(sp.code) ? sp.code : null;
  return <Buttons next={code ? `/org?code=${code}` : "/org"} />;
}

function Buttons({ next }: { next: string }) {
  return (
    <>
      {providers.map((p) => (
        <form
          key={p.id}
          action={async () => {
            "use server";
            await signIn(p.id, { redirectTo: next });
          }}
        >
          <button
            type="submit"
            className="flex w-full items-center justify-center gap-3 rounded-xl border border-ink/20 bg-paper px-4 py-3 font-semibold text-ink transition-colors hover:border-stamp"
          >
            {ICONS[p.id]}
            Continue with {p.name}
          </button>
        </form>
      ))}
    </>
  );
}
