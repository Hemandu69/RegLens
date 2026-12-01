import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { Answer } from "@/components/Answer";
import { DigestSignup } from "@/components/DigestSignup";
import { Seal } from "@/components/Guilloche";
import { formatDate } from "@/lib/format";
import type { AskResult } from "@/lib/types";

import { getShared } from "./data";

const DISCLAIMER = "RegLens is a research assistant, not legal advice.";

export async function generateMetadata({ params }: PageProps<"/a/[token]">): Promise<Metadata> {
  const { token } = await params;
  const shared = await getShared(token, false);
  if (!shared) return { title: "Shared answer not found", robots: { index: false } };
  const first = shared.claims[0]?.text ?? "";
  return {
    title: shared.question,
    description: `${first} Every line cites the RBI paragraph it came from.`.slice(0, 200),
    openGraph: { type: "article", title: shared.question, description: first.slice(0, 200) },
    twitter: { card: "summary_large_image", title: shared.question, description: first.slice(0, 200) },
  };
}

export default function SharedAnswerPage({ params }: PageProps<"/a/[token]">) {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <Suspense
        fallback={
          <div className="flex items-center gap-3 text-ink-soft" role="status">
            <Seal size={36} className="turning text-guilloche" /> Opening the answer…
          </div>
        }
      >
        <SharedView params={params} />
      </Suspense>
    </div>
  );
}

async function SharedView({ params }: Pick<PageProps<"/a/[token]">, "params">) {
  const { token } = await params;
  const shared = await getShared(token, true);
  if (!shared) notFound();
  const result: AskResult = {
    answer_id: null,
    status: "answered",
    question: shared.question,
    as_of: shared.as_of,
    claims: shared.claims,
    missing: shared.missing,
    sources: shared.sources.map((s) => ({ ...s, has_newer_version: false })),
    warnings: [],
    reason: null,
    cached: false,
    provider: null,
    model: null,
    data_notice: null,
    timings_ms: {},
    disclaimer: DISCLAIMER,
  };
  return (
    <>
      <p className="max-w-3xl text-sm text-ink-soft">
        Someone shared this RegLens answer with you. It was written on {formatDate(shared.answered_at.slice(0, 10))}{" "}
        from the rules in force on {formatDate(shared.as_of)}; rules change, so{" "}
        <Link href="/" className="text-guilloche underline decoration-1 underline-offset-4">
          ask again for today&rsquo;s text
        </Link>
        .
      </p>
      <div className="mt-6">
        <Answer result={result} />
      </div>
      <section className="mt-16 grid gap-8 rounded-2xl border border-ink/10 bg-sheet p-7 md:grid-cols-2">
        <div>
          <h2 className="text-2xl font-extrabold tracking-[-0.02em]">Ask your own question</h2>
          <p className="mt-2 text-ink-soft">
            RegLens answers from RBI&rsquo;s directions on KYC, digital lending, payments, fair
            conduct, outsourcing and fraud risk, and cites the paragraph behind every line.
          </p>
          <Link href="/" className="mt-4 inline-block rounded-xl bg-stamp px-5 py-2.5 font-semibold text-white hover:bg-stamp-deep">
            Ask RegLens
          </Link>
        </div>
        <DigestSignup compact />
      </section>
    </>
  );
}
