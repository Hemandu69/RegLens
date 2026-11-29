import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { getSession } from "@/auth";
import { Seal } from "@/components/Guilloche";
import { TiedFile } from "@/components/Illustrations";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { HistoryItem } from "@/lib/types";

export const metadata: Metadata = { title: "History" };

const STATUS: Record<string, string> = {
  answered: "Answered with citations",
  not_covered: "Not covered",
  unsupported: "Couldn't be verified",
  unavailable: "Answering was paused",
};

export default function HistoryPage() {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <h1 className="text-[clamp(2rem,4.4vw,3.2rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
        Your organisation&rsquo;s questions
      </h1>
      <p className="mt-3 max-w-[36rem] text-ink-soft">Only members of your organisation can see these.</p>
      <Suspense
        fallback={
          <div className="mt-8 flex items-center gap-3 text-ink-soft" role="status">
            <Seal size={36} className="turning text-guilloche" /> Loading…
          </div>
        }
      >
        <List />
      </Suspense>
    </div>
  );
}

async function List() {
  const session = await getSession();
  if (!session?.uid) redirect("/signin");
  if (!session.org) redirect("/org");
  const items = await api<HistoryItem[]>(`/orgs/${session.org}/history`, {
    caller: { uid: session.uid, org: session.org },
  });
  if (items.length === 0) {
    return (
      <div className="mt-12 flex flex-col items-start gap-6 sm:flex-row sm:items-center">
        <TiedFile className="h-36 w-56" />
        <p className="max-w-sm text-ink-soft">
          No questions yet. <Link href="/" className="text-guilloche underline decoration-1 underline-offset-4">Ask the first one</Link>.
        </p>
      </div>
    );
  }
  return (
    <ol className="mt-8 divide-y divide-rule rounded-2xl border border-ink/10 bg-sheet">
      {items.map((q) => (
        <li key={q.question_id} className="grid gap-1 px-5 py-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:gap-6">
          <p className="reading text-ink">{q.query}</p>
          <p className="figures text-sm text-ink-soft sm:text-right">
            {formatDate(q.asked_at)}
            <span className="block">{STATUS[q.status ?? ""] ?? "No answer stored"}</span>
            {q.as_of !== q.asked_at.slice(0, 10) && <span className="block">Rules as of {formatDate(q.as_of)}</span>}
          </p>
        </li>
      ))}
    </ol>
  );
}
