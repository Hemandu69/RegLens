import type { Metadata } from "next";
import Link from "next/link";

import { Postmark } from "@/components/Guilloche";
import { LensMascot } from "@/components/Illustrations";

export const metadata: Metadata = { title: "Page not found", robots: { index: false } };

/** 404: a paragraph that isn't in the register. Offers to turn the search into a question. */
export default function NotFound() {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-10 sm:px-8">
      <div className="relative grid items-center gap-10 overflow-hidden rounded-2xl border border-ink/15 bg-sheet p-7 sm:p-10 md:grid-cols-[minmax(0,1.2fr)_minmax(0,0.8fr)]">
        <Postmark top="NOT IN" bottom="FORCE" className="pointer-events-none absolute -right-8 -top-8 w-40 opacity-60" />
        <div>
          <p className="figures font-sans text-[clamp(4rem,12vw,8rem)] font-extrabold leading-none tracking-[-0.05em] text-stamp">
            ¶&thinsp;404
          </p>
          <h1 className="mt-4 text-[clamp(1.6rem,3.4vw,2.4rem)] font-extrabold leading-[1.1] tracking-[-0.03em]">
            This page isn&rsquo;t in the register.
          </h1>
          <p className="reading mt-3 max-w-[34rem] text-lg leading-relaxed text-ink-soft">
            The link may be old, mistyped, or point to something that was removed. If you were looking
            for a rule, ask RegLens instead: every answer cites the paragraph it came from.
          </p>

          <form action="/" method="get" className="mt-6 flex max-w-xl flex-wrap gap-2">
            <label htmlFor="nf-q" className="sr-only">Your question</label>
            <input
              id="nf-q"
              name="q"
              required
              minLength={3}
              maxLength={300}
              placeholder="For example: how long must KYC records be kept?"
              className="min-w-0 flex-1 rounded-lg border border-rule bg-paper px-3 py-2.5 text-ink"
            />
            <button type="submit" className="rounded-lg bg-stamp px-4 py-2.5 font-semibold text-white hover:bg-stamp-deep">
              Ask RegLens
            </button>
          </form>

          <nav aria-label="Where to go instead" className="mt-7 flex flex-wrap gap-x-6 gap-y-2 text-[0.95rem]">
            <Link href="/" className="font-semibold text-guilloche underline decoration-1 underline-offset-4">Home</Link>
            <Link href="/coverage" className="font-semibold text-guilloche underline decoration-1 underline-offset-4">What RegLens covers</Link>
            <Link href="/digest" className="font-semibold text-guilloche underline decoration-1 underline-offset-4">This week&rsquo;s changes</Link>
            <Link href="/recruiter" className="font-semibold text-guilloche underline decoration-1 underline-offset-4">How it&rsquo;s built</Link>
          </nav>
        </div>
        <div className="flex justify-center md:justify-end">
          <LensMascot mood="puzzled" className="h-44 w-44 -rotate-6 sm:h-56 sm:w-56" />
        </div>
      </div>
    </div>
  );
}
