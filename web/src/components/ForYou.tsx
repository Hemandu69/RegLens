import Link from "next/link";

import { currentCaller } from "@/auth";
import { api } from "@/lib/api";
import { formatDate, shortTitle } from "@/lib/format";

export type Overview = {
  org: { name: string; business_types: string[] } | null;
  today?: string;
  week?: {
    start: string;
    summary: string;
    documents: { id: number; title: string }[];
    changes: { document_id: number; document_title: string; para_no: string | null; action: string; paragraph_id: number | null }[];
    obligations: number;
    empty: boolean;
  };
  followed_changes: {
    document_id: number;
    document_title: string;
    para_no: string;
    paragraph_id: number | null;
    action: string;
    effective_from: string | null;
  }[];
  following: boolean;
  due?: {
    obligation_id: number;
    document_id: number;
    para_no: string;
    actor: string;
    action: string;
    due_date: string;
    overdue: boolean;
    mine: boolean;
    recurrence: string | null;
  }[];
  due_total?: number;
  counts?: { todo: number; in_progress: number; done: number; not_applicable: number; changed: number };
  total?: number;
};

const heading = "text-sm font-bold text-ink";
const more = "mt-3 inline-block text-sm text-guilloche underline decoration-1 underline-offset-4";

/** "What changed for me": the signed-in home panel. Renders nothing for visitors. */
export async function ForYou() {
  const caller = await currentCaller();
  if (!caller) return null;
  const o = await api<Overview>("/me/overview", { caller }).catch(() => null);
  return o ? <ForYouPanel o={o} /> : null;
}

export function ForYouPanel({ o }: { o: Overview }) {
  return (
    <section aria-labelledby="for-you" className="relative mx-auto mt-14 max-w-6xl px-5 sm:px-8">
      <div className="rounded-2xl border border-ink/15 bg-sheet p-6 shadow-[0_30px_60px_-48px_rgb(30_42_58/0.5)] sm:p-8">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="for-you" className="text-[clamp(1.4rem,2.6vw,1.9rem)] font-extrabold tracking-[-0.02em]">
            {o.org ? `What changed for ${o.org.name}` : "What changed for you"}
          </h2>
          {o.today && <p className="figures text-sm text-ink-faint">{formatDate(o.today)}</p>}
        </div>

        {!o.org ? (
          <p className="mt-3 max-w-xl text-ink-soft">
            Create or join your organisation to see this week&rsquo;s changes for your business, your
            team&rsquo;s due dates and open obligations here.{" "}
            <Link href="/org" className="text-guilloche underline decoration-1 underline-offset-4">Set it up</Link>
          </p>
        ) : (
          <div className="mt-6 grid gap-8 md:grid-cols-2 lg:grid-cols-4">
            <div>
              <h3 className={heading}>This week</h3>
              {o.week?.empty ? (
                <p className="mt-2 text-sm text-ink-soft">Nothing new for your business yet this week.</p>
              ) : (
                <>
                  <p className="mt-2 text-sm text-ink">{o.week?.summary}</p>
                  <ul className="mt-2 space-y-1.5 text-sm">
                    {o.week?.changes.slice(0, 3).map((c, i) => (
                      <li key={i}>
                        <Link href={`/documents/${c.document_id}${c.paragraph_id ? `?para=${c.paragraph_id}` : ""}`} className="text-ink hover:text-stamp">
                          <span className="figures font-semibold text-stamp">¶ {c.para_no}</span>{" "}
                          <span className="text-ink-soft">{c.action}, {shortTitle(c.document_title)}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              <Link href="/digest" className={more}>The week in full</Link>
            </div>

            <div>
              <h3 className={heading}>Due in the next 30 days</h3>
              {o.due && o.due.length > 0 ? (
                <ul className="mt-2 space-y-2 text-sm">
                  {o.due.map((d) => (
                    <li key={d.obligation_id} className="leading-snug">
                      <span className={`figures font-semibold ${d.overdue ? "text-redtape" : "text-ink"}`}>
                        {d.overdue ? "Overdue, " : ""}
                        {formatDate(d.due_date)}
                      </span>
                      {d.mine && <span className="ml-1.5 rounded-full bg-stamp/10 px-1.5 text-[0.7rem] font-semibold text-stamp">yours</span>}
                      <span className="block text-ink-soft">
                        ¶ {d.para_no}: {d.action.length > 90 ? `${d.action.slice(0, 88)}…` : d.action}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 text-sm text-ink-soft">Nothing due. Set due dates on the tracker to plan the work.</p>
              )}
              <Link href="/tracker" className={more}>Open the tracker</Link>
            </div>

            <div>
              <h3 className={heading}>Paragraphs you follow</h3>
              {o.followed_changes.length > 0 ? (
                <ul className="mt-2 space-y-1.5 text-sm">
                  {o.followed_changes.slice(0, 4).map((c, i) => (
                    <li key={i}>
                      <Link href={`/documents/${c.document_id}${c.paragraph_id ? `?para=${c.paragraph_id}` : ""}`} className="hover:text-stamp">
                        <span className="figures font-semibold text-stamp">¶ {c.para_no}</span>{" "}
                        <span className="text-ink-soft">{c.action}{c.effective_from ? `, from ${formatDate(c.effective_from)}` : ""}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 text-sm text-ink-soft">
                  {o.following ? "No approved changes in the last 30 days." : "Follow a paragraph to hear when it changes."}
                </p>
              )}
              <Link href={o.following ? "/following" : "/coverage"} className={more}>
                {o.following ? "Everything you follow" : "Find a direction to follow"}
              </Link>
            </div>

            <div>
              <h3 className={heading}>The tracker</h3>
              {o.counts && o.total ? (
                <>
                  <p className="figures mt-2 text-3xl font-extrabold tracking-[-0.03em] text-ink">
                    {o.counts.todo + o.counts.in_progress}
                    <span className="ml-1.5 text-sm font-semibold text-ink-soft">open of {o.total}</span>
                  </p>
                  <div className="mt-2 flex h-2 overflow-hidden rounded-full bg-rule" aria-hidden="true">
                    <span className="bg-guilloche" style={{ width: `${((o.counts.done + o.counts.not_applicable) / o.total) * 100}%` }} />
                    <span className="bg-stamp/60" style={{ width: `${(o.counts.in_progress / o.total) * 100}%` }} />
                  </div>
                  <p className="figures mt-1.5 text-xs text-ink-soft">
                    {o.counts.done} done, {o.counts.in_progress} in progress, {o.counts.not_applicable} not applicable
                  </p>
                  {o.counts.changed > 0 && (
                    <p className="mt-2 text-sm text-redtape">
                      {o.counts.changed} open {o.counts.changed === 1 ? "obligation's paragraph has" : "obligations' paragraphs have"} changed since review.
                    </p>
                  )}
                </>
              ) : (
                <p className="mt-2 text-sm text-ink-soft">No approved obligations for your business yet.</p>
              )}
              <Link href="/tracker/report" className={more}>Report for auditors</Link>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
