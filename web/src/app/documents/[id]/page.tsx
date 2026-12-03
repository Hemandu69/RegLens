import Link from "next/link";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import { Suspense } from "react";

import { currentCaller } from "@/auth";
import { FollowButton } from "@/components/FollowButton";
import { Redline } from "@/components/Redline";
import { Seal } from "@/components/Guilloche";
import { ScrollToTarget } from "@/components/ScrollToTarget";
import { api, ApiError } from "@/lib/api";
import { formatDate, inForce, shortTitle, todayIso } from "@/lib/format";
import type { DocumentOut, History, Paragraph, Watch } from "@/lib/types";
import { externalHref } from "@/lib/url";

export default function DocumentPage({ params, searchParams }: PageProps<"/documents/[id]">) {
  return (
    <Suspense fallback={<Loading />}>
      <DocumentView params={params} searchParams={searchParams} />
    </Suspense>
  );
}

function Loading() {
  return (
    <div className="mx-auto flex max-w-6xl items-center gap-4 px-5 py-16 sm:px-8" role="status">
      <Seal size={48} className="turning text-guilloche" />
      <p className="text-ink-soft">Opening the document…</p>
    </div>
  );
}

async function DocumentView({
  params,
  searchParams,
}: Pick<PageProps<"/documents/[id]">, "params" | "searchParams">) {
  const { id } = await params;
  const sp = await searchParams;
  await connection(); // "today" is per request, never frozen into a prerender
  const chosen = typeof sp.as_of === "string" && /^\d{4}-\d{2}-\d{2}$/.test(sp.as_of) ? sp.as_of : null;
  let asOf = chosen ?? todayIso();
  const target = typeof sp.para === "string" ? Number(sp.para) : null;

  let doc: DocumentOut;
  try {
    doc = await api<DocumentOut>(`/documents/${encodeURIComponent(id)}?as_of=${asOf}`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) notFound();
    throw err;
  }
  // A repealed direction opens on its last day in force, unless a date was chosen.
  const withdrawn = doc.document.withdrawn_on;
  if (!chosen && withdrawn && withdrawn <= asOf) {
    const lastDay = new Date(`${withdrawn}T00:00:00Z`);
    lastDay.setUTCDate(lastDay.getUTCDate() - 1);
    asOf = lastDay.toISOString().slice(0, 10);
    doc = await api<DocumentOut>(`/documents/${encodeURIComponent(id)}?as_of=${asOf}`);
  }
  const history = target ? await api<History>(`/paragraphs/${target}/history`).catch(() => null) : null;
  const caller = await currentCaller();
  const watches = caller
    ? await api<Watch[]>(`/me/watches?document_id=${encodeURIComponent(id)}`, { caller }).catch(() => [])
    : [];
  const followed = new Map(watches.map((w) => [w.para_no, w.id]));
  const d = doc.document;
  const targetPara = doc.paragraphs.find((p) => p.id === target);

  return (
    <div className="mx-auto max-w-6xl px-5 pt-6 sm:px-8">
      <p className="text-sm text-ink-soft">
        <Link href="/coverage" className="underline decoration-1 underline-offset-4 hover:text-ink">
          Coverage
        </Link>
        <span aria-hidden="true"> / </span>
        <span>{d.ref_no ?? "Document"}</span>
      </p>
      <h1 className="mt-3 max-w-4xl text-[clamp(1.8rem,3.6vw,2.8rem)] font-extrabold leading-[1.08] tracking-[-0.025em]">
        {shortTitle(d.title)}
      </h1>

      {d.withdrawn_on && (
        <p role="note" className="redtape-edge mt-5 max-w-3xl rounded-r-lg px-4 py-3 text-ink">
          RBI repealed this {d.doc_type === "master_direction" ? "direction" : "document"} on{" "}
          <strong>{formatDate(d.withdrawn_on)}</strong>. RegLens uses it only for questions about
          earlier dates; for later dates its replacement answers instead.
        </p>
      )}
      <div className="mt-5 flex flex-wrap items-end gap-x-8 gap-y-4 border-b border-rule pb-6">
        <dl className="figures grid grid-cols-[auto_auto] gap-x-4 gap-y-1 text-sm">
          <dt className="text-ink-faint">Issued</dt>
          <dd>{formatDate(d.issued_on)}</dd>
          <dt className="text-ink-faint">Showing</dt>
          <dd>The text in force on {formatDate(doc.as_of)}</dd>
          <dt className="text-ink-faint">Changes recorded</dt>
          <dd>
            {d.amendments_approved} approved
            {d.amendments_pending > 0 ? `, ${d.amendments_pending} awaiting review` : ""}
          </dd>
        </dl>
        <form className="flex items-end gap-2" action={`/documents/${d.id}`}>
          {target && <input type="hidden" name="para" value={target} />}
          <label className="flex flex-col gap-1 text-sm text-ink-soft">
            Show the text in force on
            <input
              type="date"
              name="as_of"
              defaultValue={doc.as_of}
              max={todayIso()}
              className="figures rounded-lg border border-rule bg-sheet px-3 py-2 text-ink"
            />
          </label>
          <button type="submit" className="rounded-lg border border-ink/20 px-4 py-2 font-medium hover:border-stamp hover:text-stamp">
            Show
          </button>
        </form>
        <div className="ml-auto flex flex-wrap items-center gap-4">
          <FollowButton documentId={d.id} paraNo="" watchId={followed.get("") ?? null} signedIn={Boolean(caller)} label="this direction" />
        <a
          href={externalHref(d.url)}
          target="_blank"
          rel="noreferrer"
          className="text-sm font-medium text-guilloche underline decoration-1 underline-offset-4"
        >
          Official page on rbi.org.in
        </a>
        </div>
      </div>

      <div className="mt-8 grid items-start gap-10 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <article className="min-w-0 rounded-2xl border border-ink/10 bg-sheet px-5 py-6 sm:px-10">
          {target && !targetPara && (
            <p className="redtape-edge mb-6 rounded-r-lg px-4 py-3 text-[0.95rem]">
              The paragraph you followed wasn&rsquo;t in force on {formatDate(doc.as_of)}. Its
              history is on the right.
            </p>
          )}
          <Paragraphs paragraphs={doc.paragraphs} target={target} documentId={d.id} asOf={doc.as_of} />
        </article>
        {history && (
          <VersionHistory
            history={history}
            asOf={doc.as_of}
            documentId={d.id}
            follow={
              <FollowButton
                documentId={d.id}
                paraNo={history.para_no}
                watchId={followed.get(history.para_no) ?? null}
                signedIn={Boolean(caller)}
                label={`¶ ${history.para_no}`}
                compact
              />
            }
          />
        )}
      </div>
      {targetPara && <ScrollToTarget id={`p-${targetPara.id}`} />}
    </div>
  );
}

function chapterOf(p: Paragraph): string | null {
  return p.heading_path?.split(" > ")[0] ?? null;
}

function Paragraphs({
  paragraphs,
  target,
  documentId,
  asOf,
}: {
  paragraphs: Paragraph[];
  target: number | null;
  documentId: number;
  asOf: string;
}) {
  return (
    <div className="reading">
      {paragraphs.map((p, i) => {
        const nextChapter = chapterOf(p);
        const showChapter = nextChapter && (i === 0 || nextChapter !== chapterOf(paragraphs[i - 1]));
        const isTarget = p.id === target;
        const changed = p.footnotes.find((f) => /amended|inserted|deleted|substituted/i.test(f.text));
        return (
          <div key={p.id}>
            {showChapter && (
              <h2 className="mb-3 mt-10 font-sans text-sm font-bold text-guilloche first:mt-0">{nextChapter}</h2>
            )}
            <section
              id={`p-${p.id}`}
              tabIndex={isTarget ? -1 : undefined}
              aria-current={isTarget ? "true" : undefined}
              className={`grid scroll-mt-24 grid-cols-[4.5rem_minmax(0,1fr)] gap-x-4 rounded-lg py-2.5 max-sm:grid-cols-1 max-sm:gap-y-0.5 ${isTarget ? "highlighted -mx-3 px-3" : ""}`}
            >
              <Link
                href={`/documents/${documentId}?para=${p.id}&as_of=${asOf}`}
                scroll={false}
                title="See how this paragraph changed, and follow it"
                className={`figures pt-0.5 text-right font-sans text-sm font-bold hover:text-stamp hover:underline max-sm:text-left ${isTarget ? "text-stamp" : "text-ink-faint"}`}
              >
                {p.para_no.replace(/#\d+$/, "")}
              </Link>
              <div className="min-w-0">
                {p.is_table && p.table_data ? (
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse font-sans text-sm">
                      <tbody>
                        {p.table_data.map((row, i) => (
                          <tr key={i} className="border-b border-rule">
                            {row.map((cell, j) => (
                              <td key={j} className={`px-2 py-1.5 align-top ${i === 0 ? "font-semibold" : ""}`}>
                                {cell}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="whitespace-pre-line text-ink [overflow-wrap:anywhere]">{p.text}</p>
                )}
                {changed && (
                  <p className="figures mt-1 font-sans text-[0.78rem] text-redtape [overflow-wrap:anywhere]">{changed.text}</p>
                )}
              </div>
            </section>
          </div>
        );
      })}
    </div>
  );
}

function VersionHistory({
  history,
  asOf,
  documentId,
  follow,
}: {
  history: History;
  asOf: string;
  documentId: number;
  follow: React.ReactNode;
}) {
  return (
    <aside className="lg:sticky lg:top-6" aria-label={`History of paragraph ${history.para_no}`}>
      <h2 className="text-lg font-bold">
        Paragraph <span className="figures">{history.para_no}</span> over time
      </h2>
      <div className="mt-2">{follow}</div>
      <p className="mt-1 text-[0.8rem] text-ink-faint">Followers get an email when a reviewed change to it is approved.</p>
      <ol className="mt-4 border-l-2 border-rule">
        {history.versions.map((v, i) => {
          const previous = i > 0 ? history.versions[i - 1] : null;
          const inForceNow = v.effective_from <= asOf && (!v.effective_to || v.effective_to > asOf);
          return (
            <li key={v.id} className="relative pb-5 pl-5">
              <span
                className={`absolute -left-[7px] top-1.5 h-3 w-3 rounded-full border-2 ${inForceNow ? "border-stamp bg-stamp" : "border-ink-faint bg-paper"}`}
                aria-hidden="true"
              />
              <p className={`figures text-sm ${v.effective_to ? "text-redtape" : "text-ink-soft"}`}>
                {inForce(v.effective_from, v.effective_to)}
              </p>
              <p className="reading mt-1 line-clamp-5 text-[0.92rem] leading-relaxed">{v.text}</p>
              {previous && previous.text !== v.text && <Redline before={previous.text} after={v.text} />}
              {!inForceNow && (
                <Link
                  href={`/documents/${documentId}?as_of=${v.effective_from}&para=${v.id}`}
                  className="mt-1 inline-block text-sm text-guilloche underline decoration-1 underline-offset-4"
                >
                  Read the document as it was then
                </Link>
              )}
            </li>
          );
        })}
      </ol>
      {history.gap && (
        <p className="redtape-edge mt-2 rounded-r-lg px-3 py-2 text-[0.88rem] leading-relaxed">
          This paragraph was amended, and RBI didn&rsquo;t publish the earlier wording in the
          consolidated text. RegLens won&rsquo;t answer from it for dates before the change.
        </p>
      )}
      {history.changes.length > 0 && (
        <>
          <h3 className="mt-6 text-sm font-semibold text-ink-soft">Recorded changes</h3>
          <ul className="mt-2 space-y-2 text-[0.88rem]">
            {history.changes.map((c, i) => (
              <li key={i} className="leading-snug">
                <span className="font-semibold capitalize">{c.action}</span>
                {c.effective_from ? ` on ${formatDate(c.effective_from)}` : ""}
                {c.status !== "approved" ? <span className="text-ink-faint"> (awaiting review)</span> : null}
                {c.source && (
                  <span className="block text-ink-soft">
                    {c.source_url ? (
                      <a href={externalHref(c.source_url)} target="_blank" rel="noreferrer" className="underline decoration-1 underline-offset-2">
                        {c.source}
                      </a>
                    ) : (
                      c.source
                    )}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </aside>
  );
}
