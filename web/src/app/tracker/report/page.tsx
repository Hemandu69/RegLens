import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { getSession } from "@/auth";
import { Seal } from "@/components/Guilloche";
import { PrintButton } from "@/components/PrintButton";
import { api } from "@/lib/api";
import { formatDate, shortTitle, todayIso } from "@/lib/format";
import { BUSINESS_TYPES, TRACKER_STATUSES, type Org, type Tracker, type TrackerItem } from "@/lib/types";

export const metadata: Metadata = { title: "Obligations report", robots: { index: false } };

/** A printable report of the tracker for auditors and boards: summary, then every obligation
 *  with its paragraph, owner and notes. "Print or save as PDF" uses the browser's own PDF. */
export default function ReportPage() {
  return (
    <div className="report mx-auto max-w-5xl px-5 pt-8 sm:px-8">
      <Suspense
        fallback={
          <div className="flex items-center gap-3 text-ink-soft" role="status">
            <Seal size={32} className="turning text-guilloche" /> Preparing the report…
          </div>
        }
      >
        <Report />
      </Suspense>
    </div>
  );
}

async function Report() {
  const session = await getSession();
  if (!session?.uid) redirect("/signin");
  if (!session.org) redirect("/org");
  const caller = { uid: session.uid, org: session.org };
  const [tracker, org] = await Promise.all([
    api<Tracker>(`/orgs/${session.org}/obligations`, { caller }),
    api<Org>(`/orgs/${session.org}`, { caller }),
  ]);
  const types = tracker.business_types.length
    ? tracker.business_types.map((t) => BUSINESS_TYPES.find((b) => b.value === t)?.label ?? t).join(", ")
    : "every regulated entity";
  const byDoc = new Map<string, TrackerItem[]>();
  for (const i of tracker.items) byDoc.set(i.document_title, [...(byDoc.get(i.document_title) ?? []), i]);
  const changed = tracker.items.filter((i) => i.paragraph_changed).length;

  return (
    <article>
      <div className="no-print mb-6 flex flex-wrap items-center gap-3">
        <PrintButton />
        <a href="/tracker/export.csv" className="rounded-xl border border-ink/20 px-5 py-2.5 font-semibold text-ink hover:border-stamp hover:text-stamp">
          Download CSV
        </a>
        <Link href="/tracker" className="text-guilloche underline decoration-1 underline-offset-4">Back to the tracker</Link>
      </div>

      <header className="border-b-2 border-ink pb-5">
        <p className="text-sm text-ink-soft">RegLens obligations report</p>
        <h1 className="mt-1 text-[clamp(1.8rem,3.6vw,2.6rem)] font-extrabold leading-[1.08] tracking-[-0.03em]">{org.name}</h1>
        <dl className="figures mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5 text-sm">
          <dt className="text-ink-faint">Prepared</dt>
          <dd>{formatDate(todayIso())}</dd>
          <dt className="text-ink-faint">Business</dt>
          <dd>{types}</dd>
          <dt className="text-ink-faint">Obligations</dt>
          <dd>{tracker.items.length}, each checked by a reviewer against its paragraph</dd>
        </dl>
      </header>

      <section aria-label="Summary" className="mt-6 grid grid-cols-2 gap-4 sm:grid-cols-4">
        {TRACKER_STATUSES.map((s) => (
          <div key={s.value} className="rounded-lg border border-rule px-4 py-3">
            <p className="figures text-2xl font-extrabold">{tracker.counts[s.value] ?? 0}</p>
            <p className="text-sm text-ink-soft">{s.label}</p>
          </div>
        ))}
      </section>
      {changed > 0 && (
        <p className="redtape-edge mt-4 rounded-r-lg px-4 py-2.5 text-[0.95rem]">
          {changed} {changed === 1 ? "obligation's paragraph has" : "obligations' paragraphs have"} changed since review: re-check them against the current wording.
        </p>
      )}

      {tracker.items.length === 0 ? (
        <p className="mt-10 text-ink-soft">No approved obligations for this business yet.</p>
      ) : (
        [...byDoc.entries()].map(([title, items]) => (
          <section key={title} className="report-section mt-10">
            <h2 className="text-lg font-bold">{shortTitle(title)}</h2>
            <p className="figures text-sm text-ink-faint">{items[0].ref_no}</p>
            <table className="mt-3 w-full border-collapse text-left text-[0.88rem]">
              <thead>
                <tr className="border-b border-ink/40 text-ink-soft">
                  <th scope="col" className="w-16 py-2 pr-3 font-semibold">¶</th>
                  <th scope="col" className="py-2 pr-3 font-semibold">Obligation</th>
                  <th scope="col" className="w-28 py-2 pr-3 font-semibold">Status</th>
                  <th scope="col" className="w-32 py-2 font-semibold">Owner and notes</th>
                </tr>
              </thead>
              <tbody>
                {items.map((i) => (
                  <tr key={i.obligation_id} className="break-inside-avoid border-b border-rule align-top">
                    <td className="figures py-2.5 pr-3 font-bold text-stamp">{i.para_no}</td>
                    <td className="py-2.5 pr-3">
                      <span className="font-semibold">{i.actor}</span> {i.action}
                      {i.deadline_text && <span className="block text-ink-soft">Deadline: {i.deadline_text}</span>}
                      {i.paragraph_changed && <span className="block text-redtape">Paragraph changed since review</span>}
                    </td>
                    <td className="py-2.5 pr-3">{TRACKER_STATUSES.find((s) => s.value === i.status)?.label ?? i.status}</td>
                    <td className="py-2.5">
                      {i.owner_name ?? <span className="text-ink-faint">Unassigned</span>}
                      {i.notes && <span className="block text-ink-soft">{i.notes}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        ))
      )}

      <p className="mt-10 border-t border-rule pt-4 text-[0.8rem] text-ink-faint">
        Prepared with RegLens, a research assistant, not legal advice. Each obligation cites the RBI
        paragraph it comes from; check the official text at rbi.org.in before relying on it.
      </p>
    </article>
  );
}
