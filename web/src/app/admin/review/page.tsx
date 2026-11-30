import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { getSession } from "@/auth";
import { Seal } from "@/components/Guilloche";
import { AmendmentQueue, DocumentQueue, ObligationQueue } from "@/components/ReviewQueues";
import { api, ApiError, type Caller } from "@/lib/api";
import type { ReviewAmendment, ReviewDocument, ReviewObligations, ReviewSummary } from "@/lib/types";

export const metadata: Metadata = { title: "Review" };

const PAGE = 30;

export default function ReviewPage({ searchParams }: PageProps<"/admin/review">) {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <h1 className="text-[clamp(2rem,4.4vw,3.2rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
        Review queue
      </h1>
      <p className="mt-3 max-w-[42rem] leading-relaxed text-ink-soft">
        Nothing RegLens extracts is trusted until a person checks it here. Approved obligations
        reach every team&rsquo;s tracker; approved amendments change which wording answers use
        for each date.
      </p>
      <Suspense
        fallback={
          <div className="mt-8 flex items-center gap-3 text-ink-soft" role="status">
            <Seal size={36} className="turning text-guilloche" /> Opening the queue…
          </div>
        }
      >
        <Queue searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Queue({ searchParams }: Pick<PageProps<"/admin/review">, "searchParams">) {
  const session = await getSession();
  if (!session?.uid) redirect("/signin");
  const caller: Caller = { uid: session.uid, org: session.org ?? null };
  const sp = await searchParams;
  const tab = sp.tab === "amendments" || sp.tab === "documents" ? sp.tab : "obligations";
  const doc = typeof sp.doc === "string" && /^\d+$/.test(sp.doc) ? sp.doc : "";
  const offset = typeof sp.offset === "string" && /^\d+$/.test(sp.offset) ? Number(sp.offset) : 0;

  let summary: ReviewSummary;
  try {
    summary = await api<ReviewSummary>("/admin/review/summary", { caller });
  } catch (err) {
    if (err instanceof ApiError && err.status === 403) {
      return (
        <p className="redtape-edge mt-8 max-w-xl rounded-r-lg px-4 py-3">
          The review queue is for RegLens admins. Add your email to ADMIN_EMAILS on the API.
        </p>
      );
    }
    throw err;
  }

  const tabs = [
    { id: "obligations", label: "Obligations", n: summary.obligations },
    { id: "amendments", label: "Amendment links", n: summary.amendments },
    { id: "documents", label: "Documents", n: summary.documents_unconfirmed },
  ];

  return (
    <>
      <nav aria-label="Queues" className="mt-8 flex flex-wrap gap-2 border-b border-rule pb-4">
        {tabs.map((t) => (
          <Link
            key={t.id}
            href={`/admin/review?tab=${t.id}`}
            aria-current={tab === t.id ? "page" : undefined}
            className={`flex items-baseline gap-2 rounded-xl border px-4 py-2 ${
              tab === t.id ? "border-stamp bg-stamp text-white" : "border-ink/15 bg-sheet text-ink hover:border-stamp"
            }`}
          >
            <span className="figures text-xl font-extrabold">{t.n}</span>
            <span className="text-sm">{t.label}</span>
          </Link>
        ))}
      </nav>

      {tab === "obligations" && (
        <ObligationTab caller={caller} summary={summary} doc={doc} offset={offset} />
      )}
      {tab === "amendments" && (
        <AmendmentQueue items={await api<ReviewAmendment[]>("/admin/review/amendments", { caller })} />
      )}
      {tab === "documents" && (
        <DocumentQueue items={await api<ReviewDocument[]>("/admin/review/documents", { caller })} />
      )}
    </>
  );
}

async function ObligationTab({
  caller,
  summary,
  doc,
  offset,
}: {
  caller: Caller;
  summary: ReviewSummary;
  doc: string;
  offset: number;
}) {
  const q = new URLSearchParams({ offset: String(offset), limit: String(PAGE) });
  if (doc) q.set("document_id", doc);
  const page = await api<ReviewObligations>(`/admin/review/obligations?${q}`, { caller });
  const link = (o: number, d = doc) => `/admin/review?tab=obligations${d ? `&doc=${d}` : ""}${o ? `&offset=${o}` : ""}`;

  return (
    <section className="mt-6" aria-label="Obligations waiting for review">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-ink-soft">Document:</span>
        <Link href={link(0, "")} aria-current={!doc ? "page" : undefined}
          className={`rounded-full border px-3 py-1 ${!doc ? "border-ink bg-ink text-paper" : "border-ink/15 hover:border-stamp"}`}>
          All ({summary.obligations})
        </Link>
        {summary.obligations_by_document.map((d) => (
          <Link key={d.document_id} href={link(0, String(d.document_id))}
            aria-current={doc === String(d.document_id) ? "page" : undefined}
            className={`rounded-full border px-3 py-1 ${doc === String(d.document_id) ? "border-ink bg-ink text-paper" : "border-ink/15 hover:border-stamp"}`}>
            {d.title.replace(/\s*\(\s*Updated.*$/i, "").slice(0, 48)} ({d.pending})
          </Link>
        ))}
      </div>
      {page.total === 0 ? (
        <p className="py-12 text-ink-soft">Nothing waiting here. Every extracted obligation has been reviewed.</p>
      ) : (
        <>
          <ObligationQueue key={`${doc}-${offset}`} items={page.items} />
          <nav aria-label="Pages" className="mt-6 flex items-center justify-between text-sm">
            <span className="figures text-ink-faint">
              {offset + 1}-{Math.min(offset + PAGE, page.total)} of {page.total}
            </span>
            <span className="flex gap-4">
              {offset > 0 && <Link className="text-guilloche underline decoration-1 underline-offset-4" href={link(Math.max(0, offset - PAGE))}>Previous</Link>}
              {offset + PAGE < page.total && <Link className="text-guilloche underline decoration-1 underline-offset-4" href={link(offset + PAGE)}>Next</Link>}
            </span>
          </nav>
        </>
      )}
    </section>
  );
}
