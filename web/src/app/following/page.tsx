import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { currentCaller } from "@/auth";
import { FollowButton } from "@/components/FollowButton";
import { Seal } from "@/components/Guilloche";
import { LensMascot } from "@/components/Illustrations";
import { api } from "@/lib/api";
import { formatDate, shortTitle } from "@/lib/format";
import type { Watch } from "@/lib/types";

export const metadata: Metadata = { title: "Following", robots: { index: false } };

export default function FollowingPage() {
  return (
    <div className="mx-auto max-w-4xl px-5 pt-8 sm:px-8">
      <h1 className="text-[clamp(2rem,4.4vw,3rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">Following</h1>
      <p className="mt-3 max-w-[38rem] text-ink-soft">
        The directions and paragraphs you follow. When RBI changes one and a reviewer approves the
        change, you get an email with the old and new wording.
      </p>
      <Suspense
        fallback={
          <div className="mt-10 flex items-center gap-3 text-ink-soft" role="status">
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
  const caller = await currentCaller();
  if (!caller) redirect("/signin");
  const watches = await api<Watch[]>("/me/watches", { caller });
  if (watches.length === 0) {
    return (
      <div className="mt-10 flex items-center gap-6 rounded-2xl border border-dashed border-ink/25 p-7">
        <LensMascot mood="reading" className="h-20 w-20 shrink-0" />
        <p className="text-ink-soft">
          You don&rsquo;t follow anything yet. Open a direction from{" "}
          <Link href="/coverage" className="text-guilloche underline decoration-1 underline-offset-4">Coverage</Link>,
          then press <strong>Follow this direction</strong>, or click a paragraph number and follow just that paragraph.
        </p>
      </div>
    );
  }
  const byDoc = new Map<number, Watch[]>();
  for (const w of watches) byDoc.set(w.document_id, [...(byDoc.get(w.document_id) ?? []), w]);
  return (
    <div className="mt-10 space-y-10">
      {[...byDoc.values()].map((items) => {
        const doc = items[0];
        return (
          <section key={doc.document_id} aria-labelledby={`doc-${doc.document_id}`}>
            <h2 id={`doc-${doc.document_id}`} className="text-lg font-bold">
              <Link href={`/documents/${doc.document_id}`} className="underline decoration-rule decoration-1 underline-offset-4 hover:decoration-stamp">
                {shortTitle(doc.document_title)}
              </Link>
            </h2>
            <p className="figures text-sm text-ink-faint">
              {doc.ref_no}
              {doc.withdrawn_on && <span className="text-redtape">, repealed {formatDate(doc.withdrawn_on)}</span>}
            </p>
            <ul className="mt-3 divide-y divide-rule border-y border-rule">
              {items.map((w) => (
                <li key={w.id} className="flex flex-wrap items-start gap-x-5 gap-y-2 py-4">
                  <div className="min-w-0 flex-1">
                    <p className="font-sans text-sm font-bold text-stamp">
                      {w.para_no ? (
                        <Link href={`/documents/${w.document_id}${w.paragraph_id ? `?para=${w.paragraph_id}` : ""}`} className="hover:underline">
                          ¶ {w.para_no}
                        </Link>
                      ) : (
                        "The whole direction"
                      )}
                    </p>
                    {w.text && <p className="reading mt-1 line-clamp-3 text-[0.95rem] text-ink">{w.text}</p>}
                    <p className="mt-1 text-[0.8rem] text-ink-faint">
                      {w.last_changed ? `Last changed in force from ${formatDate(w.last_changed)}` : "No approved changes yet"}
                    </p>
                  </div>
                  <FollowButton documentId={w.document_id} paraNo={w.para_no} watchId={w.id} signedIn label="" compact />
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
