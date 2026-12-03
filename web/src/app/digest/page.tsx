import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Postmark, Seal } from "@/components/Guilloche";
import { TiedFile } from "@/components/Illustrations";
import { Reveal } from "@/components/Reveal";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { BUSINESS_TYPES, type BusinessType } from "@/lib/types";
import { DigestSignup } from "@/components/DigestSignup";
import { externalHref } from "@/lib/url";

export const metadata: Metadata = { title: "This week" };

type Doc = {
  id: number;
  title: string;
  ref_no: string | null;
  doc_type: string;
  issued_on: string | null;
  url: string;
};
type Change = {
  document_id: number;
  document_title: string;
  para_no: string | null;
  action: string;
  effective_from: string | null;
  source: string | null;
  paragraph_id: number | null;
};
type NewObligation = {
  id: number;
  document_id: number;
  para_no: string;
  paragraph_id: number;
  actor: string;
  action: string;
  deadline_text: string | null;
};
type Digest = {
  week_start: string;
  week_end: string;
  business_types: BusinessType[];
  documents: Doc[];
  unchecked: Doc[];
  changes: Change[];
  obligations: NewObligation[];
  summary: string;
  audience: string;
  history_note: string | null;
  previous_week: string;
  next_week: string | null;
  latest_week: string;
  in_progress: boolean;
};

const ACTION: Record<string, string> = {
  amend: "Amended",
  substitute: "Replaced",
  insert: "Inserted",
  delete: "Deleted",
};

export default function DigestPage({ searchParams }: PageProps<"/digest">) {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <Suspense
        fallback={
          <div className="flex items-center gap-3 text-ink-soft" role="status">
            <Seal size={36} className="turning text-guilloche" /> Gathering the
            week…
          </div>
        }
      >
        <Week searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

function href(week: string | null, type: string | null) {
  const q = new URLSearchParams();
  if (week) q.set("week", week);
  if (type) q.set("type", type);
  const s = q.toString();
  return s ? `/digest?${s}` : "/digest";
}

async function Week({
  searchParams,
}: Pick<PageProps<"/digest">, "searchParams">) {
  const sp = await searchParams;
  const week =
    typeof sp.week === "string" && /^\d{4}-\d{2}-\d{2}$/.test(sp.week)
      ? sp.week
      : null;
  const type = BUSINESS_TYPES.some((b) => b.value === sp.type)
    ? (sp.type as BusinessType)
    : null;
  const q = new URLSearchParams();
  if (week) q.set("week", week);
  if (type) q.set("business_type", type);
  const d = await api<Digest>(`/digest?${q.toString()}`);
  const empty =
    !d.documents.length &&
    !d.unchecked.length &&
    !d.changes.length &&
    !d.obligations.length;

  return (
    <>
      <p className="figures text-sm font-semibold text-guilloche">
        {formatDate(d.week_start)} to {formatDate(d.week_end)}
      </p>
      <h1 className="mt-2 max-w-[18ch] text-[clamp(2rem,4.4vw,3.2rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
        {d.in_progress
          ? "This week in the RBI rules"
          : `The week of ${formatDate(d.week_start)} in the RBI rules`}
      </h1>
      {d.in_progress && (
        <p className="mt-2 text-sm text-ink-faint">
          So far. The week ends on Sunday.
        </p>
      )}

      <nav aria-label="Business type" className="mt-6 flex flex-wrap gap-2">
        {[{ value: null, label: "Everyone" }, ...BUSINESS_TYPES].map((b) => (
          <Link
            key={b.label}
            href={href(week, b.value)}
            aria-current={type === b.value ? "page" : undefined}
            className={`rounded-full border px-3.5 py-1.5 text-sm transition-colors ${
              type === b.value
                ? "border-stamp bg-stamp text-white"
                : "border-ink/15 bg-paper/80 text-ink-soft hover:border-stamp hover:text-ink"
            }`}
          >
            {b.label}
          </Link>
        ))}
      </nav>

      <div className="relative">
        <Postmark
          top={formatDate(d.week_start).split(" ").slice(0, 2).join(" ").toUpperCase()}
          bottom={d.week_start.slice(0, 4)}
          className="pointer-events-none absolute -top-16 left-[46rem] hidden w-64 xl:block"
        />
        <article className="mt-8 max-w-3xl rounded-2xl border border-ink/10 border-l-4 border-l-stamp bg-sheet px-6 py-7 shadow-[0_24px_48px_-36px_rgb(30_42_58/0.45)] sm:px-9">
          <p className="text-xl font-bold leading-snug text-ink sm:text-2xl">
            {d.summary}
          </p>

          {empty && (
            <div className="mt-6 flex flex-col items-start gap-4 sm:flex-row sm:items-center">
              <TiedFile className="h-24 w-36 shrink-0" />
              <p className="text-ink-soft">
                A quiet week. Nothing new was published or changed in the rules
                RegLens tracks for {d.audience}.
              </p>
            </div>
          )}

          {d.documents.length > 0 && (
            <Section title="New documents" tone="text-stamp">
              {d.documents.map((doc) => (
                <DocItem key={doc.id} doc={doc} />
              ))}
            </Section>
          )}
          {d.unchecked.length > 0 && (
            <Section
              title={
                type
                  ? "Also published, not yet checked for your business"
                  : "Also published"
              }
              tone="text-ink-soft"
            >
              {type && (
                <p className="-mt-1 mb-3 text-sm text-ink-faint">
                  Nobody has confirmed which businesses these bind yet, so
                  they&rsquo;re shown rather than guessed away.
                </p>
              )}
              {d.unchecked.map((doc) => (
                <DocItem key={doc.id} doc={doc} />
              ))}
            </Section>
          )}
          {d.changes.length > 0 && (
            <Section title="Rule changes" tone="text-redtape">
              {d.changes.map((c, i) => (
                <li key={i} className="redtape-edge rounded-r-lg px-4 py-2.5">
                  <Link
                    href={`/documents/${c.document_id}?para=${c.paragraph_id ?? ""}`}
                    className="reading font-semibold text-ink underline decoration-ink/25 underline-offset-4 hover:decoration-ink"
                  >
                    {ACTION[c.action] ?? c.action} paragraph {c.para_no ?? "?"}
                  </Link>
                  <p className="mt-0.5 text-sm text-ink-soft">
                    {c.document_title}, in force from{" "}
                    {c.effective_from
                      ? formatDate(c.effective_from)
                      : "a date not stated"}
                  </p>
                </li>
              ))}
            </Section>
          )}
          {d.obligations.length > 0 && (
            <Section title="New obligations" tone="text-guilloche">
              {d.obligations.map((o) => (
                <li key={o.id}>
                  <p className="reading text-ink">{o.action}</p>
                  <p className="mt-0.5 text-sm text-ink-soft">
                    {o.actor},{" "}
                    <Link
                      href={`/documents/${o.document_id}?para=${o.paragraph_id}`}
                      className="underline decoration-1 underline-offset-4"
                    >
                      paragraph {o.para_no}
                    </Link>
                    {o.deadline_text && (
                      <span className="ml-2 rounded-full bg-highlight/50 px-2 py-0.5 text-ink">
                        {o.deadline_text}
                      </span>
                    )}
                  </p>
                </li>
              ))}
              <li>
                <Link
                  href="/tracker"
                  className="text-sm font-semibold text-stamp underline decoration-1 underline-offset-4"
                >
                  Assign them in your tracker
                </Link>
              </li>
            </Section>
          )}
          {d.history_note && (
            <p className="mt-8 border-t border-rule pt-5 text-sm leading-relaxed text-ink-soft">
              {d.history_note}
            </p>
          )}
        </article>
      </div>

      <nav
        aria-label="Weeks"
        className="mt-6 flex max-w-3xl justify-between text-sm"
      >
        <Link
          href={href(d.previous_week, type)}
          className="text-guilloche underline decoration-1 underline-offset-4"
        >
          Week before
        </Link>
        {d.next_week && (
          <Link
            href={href(d.next_week, type)}
            className="text-guilloche underline decoration-1 underline-offset-4"
          >
            Week after
          </Link>
        )}
      </nav>
      <p className="mt-8 max-w-3xl text-sm text-ink-faint">
        Members of an organisation get this by email every Monday.{" "}
        <Link href="/org" className="underline decoration-1 underline-offset-4">
          Manage the email
        </Link>
        . Only changes a person has reviewed appear here.
      </p>
      <section className="mt-12 rounded-2xl border border-ink/10 bg-sheet p-7">
        <DigestSignup />
      </section>
    </>
  );
}

function Section({
  title,
  tone,
  children,
}: {
  title: string;
  tone: string;
  children: React.ReactNode;
}) {
  return (
    <Reveal as="section" className="mt-8">
      <h2 className={`mb-3 font-sans text-sm font-bold ${tone}`}>{title}</h2>
      <ul className="space-y-4">{children}</ul>
    </Reveal>
  );
}

function DocItem({ doc }: { doc: Doc }) {
  return (
    <li>
      <a
        href={externalHref(doc.url)}
        className="reading text-ink underline decoration-ink/25 underline-offset-4 hover:decoration-ink"
        rel="noopener"
      >
        {doc.title}
      </a>
      <p className="figures mt-0.5 text-sm text-ink-soft">
        {doc.ref_no ?? doc.doc_type.replace("_", " ")}, issued{" "}
        {doc.issued_on ? formatDate(doc.issued_on) : "date not stated"}
      </p>
    </li>
  );
}
