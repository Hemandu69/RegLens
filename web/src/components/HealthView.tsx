import Link from "next/link";

import { formatDate } from "@/lib/format";

type JobOut = {
  type: string;
  status: string;
  finished_at: string;
  result: Record<string, unknown> | null;
  error: string | null;
} | null;
export type Health = {
  now: string;
  imports: {
    last_success: JobOut;
    hours_since: number | null;
    stale: boolean;
    last_daily_run: JobOut;
    documents: number;
    waiting_for_pdf: number;
  };
  failures: NonNullable<JobOut>[];
  review: {
    amendments: number;
    obligations: number;
    obligations_approved: number;
  };
  index: {
    current_paragraphs: number;
    unindexed_paragraphs: number;
    last_embedded_at: string | null;
    versions: { version: string | null; chunks: number }[];
  };
  questions: {
    per_day: { day: string; answers: number; declined: number }[];
    week: {
      answers: number;
      declined: number;
      p50_ms: number | null;
      p95_ms: number | null;
      cost_usd: number;
    };
  };
  llm_today: {
    provider: string;
    model: string;
    requests: number;
    rate_limited: number;
  }[];
  digest: JobOut;
  contact?: { received_7d: number; not_emailed_7d: number; contact_to_set: boolean; email_backend: string };
  evals: Record<
    string,
    { key: string; label: string; value: number; at: string; git_sha: string }[]
  >;
};

function duration(ms: number): string {
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
}

/** The 14 days ending today, with zero for days nobody asked. */
function fillDays(
  days: Health["questions"]["per_day"],
  now: string,
): Health["questions"]["per_day"] {
  const byDay = new Map(days.map((d) => [d.day, d]));
  const end = Date.parse(`${now.slice(0, 10)}T00:00:00Z`);
  return Array.from({ length: 14 }, (_, i) => {
    const day = new Date(end - (13 - i) * 86_400_000)
      .toISOString()
      .slice(0, 10);
    return byDay.get(day) ?? { day, answers: 0, declined: 0 };
  });
}

function ago(iso: string | null | undefined, now: string): string {
  if (!iso) return "never";
  const h = (Date.parse(now) - Date.parse(iso)) / 3_600_000;
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min ago`;
  if (h < 48) return `${Math.round(h)} h ago`;
  return `${Math.round(h / 24)} days ago`;
}

/** The admin dashboard body. Counts and timings only. */
export function HealthView({ h }: { h: Health }) {
  const w = h.questions.week;
  const declinedPct = w.answers
    ? Math.round((100 * w.declined) / w.answers)
    : null;

  return (
    <div className="mt-8 space-y-10">
      <section
        aria-label="At a glance"
        className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"
      >
        <Tile
          label="Last RBI import"
          value={ago(h.imports.last_success?.finished_at, h.now)}
          note={
            h.imports.stale
              ? "Overdue: the daily import hasn't succeeded in 36 hours"
              : `${h.imports.documents} documents held`
          }
          alarm={h.imports.stale}
        />
        <Tile
          label="Waiting for review"
          value={`${h.review.amendments + h.review.obligations}`}
          note={`${h.review.amendments} amendment links, ${h.review.obligations} obligations`}
          alarm={false}
        />
        <Tile
          label="Paragraphs not searchable yet"
          value={`${h.index.unindexed_paragraphs}`}
          note={
            h.index.unindexed_paragraphs
              ? "Run the embed step (the daily job does it)"
              : `All ${h.index.current_paragraphs} current paragraphs indexed`
          }
          alarm={h.index.unindexed_paragraphs > 0}
        />
        <Tile
          label="Answer time, last 7 days"
          value={w.p50_ms === null ? "No answers" : duration(w.p50_ms)}
          note={
            w.p95_ms === null
              ? "Nobody asked this week"
              : `Typical; slowest 5% over ${duration(w.p95_ms)}. ${declinedPct}% declined.`
          }
          alarm={false}
        />
      </section>

      <section aria-labelledby="per-day">
        <h2 id="per-day" className="text-lg font-bold">
          Answers per day, last 14 days
        </h2>
        <AnswersChart days={fillDays(h.questions.per_day, h.now)} />
      </section>

      <div className="grid items-start gap-10 lg:grid-cols-2">
        <section aria-labelledby="llm">
          <h2 id="llm" className="text-lg font-bold">
            Free LLM use today
          </h2>
          {h.llm_today.length === 0 ? (
            <p className="mt-2 text-ink-soft">No LLM requests yet today.</p>
          ) : (
            <table className="mt-3 w-full text-left text-sm">
              <thead className="text-ink-faint">
                <tr>
                  <th className="py-1.5 font-medium">Provider and model</th>
                  <th className="py-1.5 text-right font-medium">Requests</th>
                  <th className="py-1.5 text-right font-medium">
                    Rate-limited
                  </th>
                </tr>
              </thead>
              <tbody className="figures divide-y divide-rule">
                {h.llm_today.map((u) => (
                  <tr key={`${u.provider}:${u.model}`}>
                    <td className="py-2 font-sans">
                      {u.provider}{" "}
                      <span className="text-ink-faint">{u.model}</span>
                    </td>
                    <td className="py-2 text-right">{u.requests}</td>
                    <td className="py-2 text-right">{u.rate_limited}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <p className="mt-2 text-sm text-ink-faint">
            Spent this week: ${w.cost_usd.toFixed(2)} (free tiers only).
          </p>
        </section>

        <section aria-labelledby="runs">
          <h2 id="runs" className="text-lg font-bold">
            Scheduled jobs
          </h2>
          <dl className="mt-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
            <dt className="text-ink-faint">Daily import</dt>
            <dd>
              <JobLine job={h.imports.last_daily_run} now={h.now} />
            </dd>
            <dt className="text-ink-faint">Weekly digest</dt>
            <dd>
              <JobLine job={h.digest} now={h.now} />
            </dd>
            <dt className="text-ink-faint">PDFs to fetch by hand</dt>
            <dd>{h.imports.waiting_for_pdf}</dd>
            {h.contact && (
              <>
                <dt className="text-ink-faint">Contact messages, 7 days</dt>
                <dd>
                  {h.contact.received_7d} received
                  {h.contact.not_emailed_7d > 0 && (
                    <span className="block font-semibold text-redtape">
                      {h.contact.not_emailed_7d} not emailed:{" "}
                      {!h.contact.contact_to_set
                        ? "CONTACT_TO isn't set on the API"
                        : h.contact.email_backend !== "resend" && h.contact.email_backend !== "smtp"
                          ? `EMAIL_BACKEND is "${h.contact.email_backend}", so nothing is sent`
                          : "check the API logs for \"email not sent\""}
                    </span>
                  )}
                </dd>
              </>
            )}
          </dl>
          {h.failures.length > 0 && (
            <>
              <h3 className="mt-6 text-sm font-bold text-redtape">
                Failures in the last 14 days
              </h3>
              <ul className="mt-2 space-y-2">
                {h.failures.map((f, i) => (
                  <li
                    key={i}
                    className="redtape-edge rounded-r-lg px-3 py-2 text-sm"
                  >
                    <span className="font-semibold">
                      {f.type.replace(/_/g, " ")}
                    </span>
                    , {ago(f.finished_at, h.now)}
                    {f.error && (
                      <span className="block break-words text-ink-soft">
                        {f.error.slice(0, 220)}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      </div>

      <section aria-labelledby="evals">
        <h2 id="evals" className="text-lg font-bold">
          Latest evaluation
        </h2>
        {Object.keys(h.evals).length === 0 ? (
          <p className="mt-2 text-ink-soft">
            No evaluation runs stored yet. They are recorded by the evaluation
            scripts in <code>eval/</code>.
          </p>
        ) : (
          <div className="mt-3 grid gap-4 sm:grid-cols-2">
            {Object.entries(h.evals).map(([split, rows]) => (
              <div
                key={split}
                className="rounded-2xl border border-ink/10 bg-sheet p-5"
              >
                <p className="text-sm font-semibold text-ink">
                  {split === "dev"
                    ? "Development questions (used for tuning)"
                    : "Held-out questions (never tuned on)"}
                </p>
                <dl className="mt-3 grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-1.5 text-sm">
                  {rows.map((r) => (
                    <div key={r.key} className="contents">
                      <dt className="text-ink-soft">
                        {r.label}
                        <span className="block text-xs text-ink-faint">
                          {formatDate(r.at)}, {r.git_sha}
                        </span>
                      </dt>
                      <dd className="figures text-right text-base font-bold">
                        {Math.round(r.value * 1000) / 10}%
                      </dd>
                    </div>
                  ))}
                </dl>
              </div>
            ))}
          </div>
        )}
      </section>

      <p className="text-sm text-ink-faint">
        Work the review queues in the browser:{" "}
        <Link href="/admin/review" className="font-semibold text-stamp underline decoration-1 underline-offset-4">
          open the review queue
        </Link>
        .{" "}
        <Link
          href="/digest"
          className="underline decoration-1 underline-offset-4"
        >
          See this week&rsquo;s digest
        </Link>
        .
      </p>
    </div>
  );
}

function Tile({
  label,
  value,
  note,
  alarm,
}: {
  label: string;
  value: string;
  note: string;
  alarm: boolean;
}) {
  return (
    <div
      className={`rounded-2xl border bg-sheet px-5 py-4 ${alarm ? "redtape-edge border-redtape/40" : "border-ink/10"}`}
    >
      <p className="text-sm text-ink-soft">{label}</p>
      <p className="figures mt-1 text-3xl font-extrabold tracking-[-0.02em] text-ink">
        {value}
      </p>
      <p
        className={`mt-1 text-sm ${alarm ? "font-semibold text-redtape" : "text-ink-faint"}`}
      >
        {note}
      </p>
    </div>
  );
}

function JobLine({ job, now }: { job: JobOut; now: string }) {
  if (!job) return <span className="text-ink-faint">Hasn&rsquo;t run yet</span>;
  const failed = job.status === "failed";
  return (
    <span>
      <span className={failed ? "font-semibold text-redtape" : ""}>
        {failed ? "Failed" : "Succeeded"}
      </span>
      , {ago(job.finished_at, now)}
    </span>
  );
}

/** Single series, so no legend: the heading names it. Declined answers are in each bar's
 *  tooltip and in the table below. Bars are the stamp violet (validated against the sheet). */
function AnswersChart({ days }: { days: Health["questions"]["per_day"] }) {
  if (days.every((d) => d.answers === 0))
    return (
      <p className="mt-2 text-ink-soft">
        No questions answered in the last 14 days.
      </p>
    );
  const max = Math.max(...days.map((d) => d.answers), 1);
  const H = 140;
  return (
    <figure className="mt-4">
      <div className="relative rounded-2xl border border-ink/10 bg-sheet px-4 pb-3 pt-6">
        <div
          className="pointer-events-none absolute inset-x-4 top-6 border-t border-dashed border-rule"
          aria-hidden="true"
        />
        <span
          className="figures absolute right-4 top-1.5 text-xs text-ink-faint"
          aria-hidden="true"
        >
          {max}
        </span>
        <ol
          className="flex items-end gap-[2px]"
          style={{ height: H }}
          aria-hidden="true"
        >
          {days.map((d) => (
            <li
              key={d.day}
              className="group relative flex h-full flex-1 items-end justify-center"
            >
              <span
                className="block w-full max-w-10 rounded-t-[4px] bg-stamp transition-opacity group-hover:opacity-80"
                style={{ height: d.answers ? Math.max(3, (d.answers / max) * H) : 0 }}
              />
              <span className="pointer-events-none absolute bottom-full z-10 mb-1 hidden whitespace-nowrap rounded-lg bg-ink px-2.5 py-1.5 text-xs text-paper shadow group-hover:block">
                {formatDate(d.day)}: {d.answers} answers, {d.declined} declined
              </span>
            </li>
          ))}
        </ol>
        <div
          className="figures mt-2 flex justify-between text-xs text-ink-faint"
          aria-hidden="true"
        >
          <span>{formatDate(days[0].day)}</span>
          <span>{formatDate(days[days.length - 1].day)}</span>
        </div>
      </div>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer text-ink-soft">
          Show as a table
        </summary>
        <table className="figures mt-2 w-full max-w-md text-left">
          <thead className="font-sans text-ink-faint">
            <tr>
              <th className="py-1 font-medium">Day</th>
              <th className="py-1 text-right font-medium">Answers</th>
              <th className="py-1 text-right font-medium">Declined</th>
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.day} className="border-t border-rule">
                <td className="py-1">{formatDate(d.day)}</td>
                <td className="py-1 text-right">{d.answers}</td>
                <td className="py-1 text-right">{d.declined}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
