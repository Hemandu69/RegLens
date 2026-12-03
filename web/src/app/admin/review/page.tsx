import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { getSession } from "@/auth";
import { Seal } from "@/components/Guilloche";
import { ApprovalBatches, type ApprovalBatch } from "@/components/ApprovalBatches";
import { ChapterActions, ProgressPanel } from "@/components/ReviewProgress";
import { AmendmentQueue, DocumentQueue, KeyboardHelp, ObligationQueue } from "@/components/ReviewQueues";
import { api, ApiError, type Caller } from "@/lib/api";
import type { ReviewAmendment, ReviewDocument, ReviewObligations, ReviewProgress, ReviewSummary } from "@/lib/types";

export const metadata: Metadata = { title: "Review" };

const PAGE = 30;

export default function ReviewPage({ searchParams }: PageProps<"/admin/review">) {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <h1 className="text-[clamp(2rem,4.4vw,3.2rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
        Review queue
      </h1>
      <p className="mt-3 max-w-[42rem] leading-relaxed text-ink-soft">
        Nothing RegLens extracts is trusted until it&rsquo;s decided here. A rule check settles
        plain duties and non-duties, each with its reason in the note; anything borderline waits
        for a person, and every amendment is approved by one. Approved obligations reach every
        team&rsquo;s tracker; approved amendments change which wording answers use for each date.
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
  const chapter = doc && typeof sp.chapter === "string" ? sp.chapter.slice(0, 300) : null;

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
        <ObligationTab caller={caller} summary={summary} doc={doc} chapter={chapter} offset={offset} />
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
  chapter,
  offset,
}: {
  caller: Caller;
  summary: ReviewSummary;
  doc: string;
  chapter: string | null;
  offset: number;
}) {
  const size = chapter !== null ? 100 : PAGE; // a whole chapter on one page where possible
  const q = new URLSearchParams({ offset: String(offset), limit: String(size) });
  if (doc) q.set("document_id", doc);
  if (chapter !== null) q.set("chapter", chapter);
  const [page, progress, batches] = await Promise.all([
    api<ReviewObligations>(`/admin/review/obligations?${q}`, { caller }),
    api<ReviewProgress[]>("/admin/review/progress", { caller }),
    api<ApprovalBatch[]>("/admin/review/approvals", { caller }).catch(() => []),
  ]);
  const to = (d: string, c: string | null = null, o = 0) =>
    `/admin/review?tab=obligations${d ? `&doc=${d}` : ""}${d && c !== null ? `&chapter=${encodeURIComponent(c)}` : ""}${o ? `&offset=${o}` : ""}`;
  const link = (o: number) => to(doc, chapter, o);
  return (
    <section className="mt-6" aria-label="Obligations waiting for review">
      <ProgressPanel docs={progress} doc={doc} chapter={chapter} />
      <ApprovalBatches batches={batches} />
      <KeyboardHelp />
      {doc && chapter !== null && page.total > 0 && (
        <ChapterActions documentId={Number(doc)} chapter={chapter} count={page.total} />
      )}
      <p className="sr-only">{summary.obligations} obligations wait for review in total.</p>
      {page.total === 0 ? (
        <p className="py-12 text-ink-soft">Nothing waiting here. Every extracted obligation has been reviewed.</p>
      ) : (
        <>
          <ObligationQueue
            key={`${doc}-${chapter}-${offset}`}
            items={page.items}
            total={page.total}
            filter={{ document_id: doc ? Number(doc) : null, chapter }}
          />
          <nav aria-label="Pages" className="mt-6 flex items-center justify-between text-sm">
            <span className="figures text-ink-faint">
              {offset + 1}-{Math.min(offset + size, page.total)} of {page.total}
            </span>
            <span className="flex gap-4">
              {offset > 0 && <Link className="text-guilloche underline decoration-1 underline-offset-4" href={link(Math.max(0, offset - size))}>Previous</Link>}
              {offset + size < page.total && <Link className="text-guilloche underline decoration-1 underline-offset-4" href={link(offset + size)}>Next</Link>}
            </span>
          </nav>
        </>
      )}
    </section>
  );
}
