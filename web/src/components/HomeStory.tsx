import Link from "next/link";

import { CountUp } from "@/components/CountUp";
import { Postmark, WaveBand } from "@/components/Guilloche";
import { Reveal } from "@/components/Reveal";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { DocumentSummary } from "@/lib/types";

/** How an answer is made: a real sequence, so the steps are numbered. Each picture plays
 *  once when it scrolls into view (see .reveal in globals.css). */
export function HowItWorks() {
  return (
    <section aria-labelledby="how" className="mx-auto mt-28 max-w-6xl px-5 sm:px-8">
      <Reveal>
        <h2 id="how" className="max-w-[20ch] text-[clamp(1.8rem,3.6vw,2.8rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
          How an answer is made
        </h2>
        <p className="mt-3 max-w-[36rem] text-ink-soft">
          Three steps, every time. If any of them fails, RegLens says so instead of answering.
        </p>
      </Reveal>
      <ol className="mt-10 grid gap-5 md:grid-cols-3">
        <Step n={1} delay={0} title="Read every direction, paragraph by paragraph" body="Each RBI direction is split at its own numbering, so an answer can point at 38(d), not just a PDF.">
          <Strips />
        </Step>
        <Step n={2} delay={120} title="Find the wording in force on your date" body="Amended paragraphs keep every version with its dates. Superseded text is never used for today.">
          <Versions />
        </Step>
        <Step n={3} delay={240} title="Write only what they say, and cite each line" body="Every sentence carries the paragraph it came from. No supporting paragraph, no sentence.">
          <Cited />
        </Step>
      </ol>
    </section>
  );
}

function Step({
  n,
  title,
  body,
  delay,
  children,
}: {
  n: number;
  title: string;
  body: string;
  delay: number;
  children: React.ReactNode;
}) {
  return (
    <Reveal as="li" delay={delay} className="flex flex-col rounded-2xl border border-ink/10 bg-sheet p-6">
      <div className="relative h-36 overflow-hidden rounded-xl border border-rule bg-paper px-4 py-3" aria-hidden="true">
        {children}
      </div>
      <p className="figures mt-5 text-sm font-bold text-stamp">Step {n}</p>
      <h3 className="mt-1 text-lg font-bold leading-snug">{title}</h3>
      <p className="mt-2 text-[0.95rem] leading-relaxed text-ink-soft">{body}</p>
    </Reveal>
  );
}

function Strips() {
  const rows: [string, number][] = [["38", 92], ["38(a)", 78], ["38(b)", 85], ["38(c)", 64], ["38(d)", 88]];
  return (
    <div className="space-y-2">
      {rows.map(([no, w], i) => (
        <div key={no} className="flex items-center gap-3">
          <span className="figures w-10 text-right font-sans text-[0.7rem] font-bold text-ink-faint">{no}</span>
          <span className="strip block h-2 rounded-full bg-ink/15" style={{ width: `${w}%`, "--i": i } as React.CSSProperties} />
        </div>
      ))}
    </div>
  );
}

function Versions() {
  return (
    <div className="relative h-full font-sans text-[0.75rem]">
      <div className="relative rounded-lg border border-rule bg-sheet px-3 py-2">
        <p className="font-semibold text-ink-soft">Version from 25 Feb 2016</p>
        <span className="mt-1.5 block h-1.5 w-4/5 rounded-full bg-ink/15" />
        <span className="tape absolute inset-x-2 top-1/2 block h-[3px] -rotate-2 bg-redtape" />
      </div>
      <div className="mt-2 rounded-lg border border-guilloche/50 bg-sheet px-3 py-2">
        <p className="font-semibold text-guilloche">Version from 28 Apr 2023</p>
        <span className="mt-1.5 block h-1.5 w-2/3 rounded-full bg-guilloche/30" />
      </div>
      <span className="pin absolute bottom-0 right-0 rounded-full bg-ink px-2.5 py-1 text-[0.7rem] font-semibold text-paper">
        Rules in force on your date
      </span>
    </div>
  );
}

function Cited() {
  return (
    <div className="relative h-full pr-14">
      <p className="reading text-[0.85rem] leading-relaxed text-ink">
        <span className="sweep px-0.5">Identification records are kept for at least five years</span> after the
        relationship ends.{" "}
        <span className="whitespace-nowrap rounded bg-stamp/10 px-1 font-sans text-[0.7rem] font-bold text-stamp">¶ 46(b)</span>
      </p>
      <span className="landing stamp absolute bottom-1 right-0 px-2 py-0.5 font-sans text-[0.8rem] font-extrabold">Cited</span>
    </div>
  );
}

/** Live figures from the API. Rendered at request time; hidden if the API can't be reached. */
export async function LiveRegister() {
  let docs: DocumentSummary[];
  let week: { summary: string; week_start: string; week_end: string } | null = null;
  try {
    docs = await api<DocumentSummary[]>("/documents");
    week = await api<{ summary: string; week_start: string; week_end: string }>("/digest").catch(() => null);
  } catch {
    return null;
  }
  const paragraphs = docs.reduce((n, d) => n + d.paragraphs, 0);
  const changes = docs.reduce((n, d) => n + d.amendments_approved, 0);
  const figures = [
    { n: docs.length, label: "RBI documents held", note: "Directions, circulars and notifications" },
    { n: paragraphs, label: "paragraphs read", note: "Each one citable on its own" },
    { n: changes, label: "rule changes tracked", note: "Every one checked by a person" },
  ];
  return (
    <section aria-labelledby="register" className="relative mt-28 bg-ink text-paper">
      <WaveBand className="absolute -top-6 h-12 w-full text-ink" />
      <div className="mx-auto grid max-w-6xl gap-12 px-5 py-20 sm:px-8 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div>
          <Reveal>
            <h2 id="register" className="text-[clamp(1.8rem,3.6vw,2.8rem)] font-extrabold leading-[1.05] tracking-[-0.03em]">
              The register, as of today
            </h2>
            <p className="mt-3 max-w-[34rem] text-paper/70">
              Imported from rbi.org.in every morning. Nothing reaches an answer until it has
              been read, numbered and, for changes, checked by a reviewer.
            </p>
          </Reveal>
          <dl className="mt-10 grid gap-8 sm:grid-cols-3">
            {figures.map((f, i) => (
              <Reveal key={f.label} delay={i * 120}>
                <dd className="text-[clamp(2.4rem,5vw,3.6rem)] font-extrabold leading-none tracking-[-0.03em] text-highlight">
                  <CountUp value={f.n} />
                </dd>
                <dt className="mt-2 font-semibold">{f.label}</dt>
                <p className="mt-1 text-sm text-paper/60">{f.note}</p>
              </Reveal>
            ))}
          </dl>
        </div>
        {week && (
          <Reveal delay={200}>
            <Link
              href="/digest"
              className="group relative block rounded-2xl border border-paper/15 bg-paper/5 p-6 transition-colors hover:border-highlight/60 hover:bg-paper/10"
            >
              <Postmark
                top={formatDate(week.week_start).split(" ").slice(0, 2).join(" ").toUpperCase()}
                bottom={week.week_start.slice(0, 4)}
                className="pointer-events-none absolute -right-10 -top-14 w-36 text-highlight! opacity-80"
              />
              <p className="pr-16 text-sm text-paper/60">
                This week, {formatDate(week.week_start)} to {formatDate(week.week_end)}
              </p>
              <p className="mt-3 max-w-[16rem] text-xl font-bold leading-snug">{week.summary}</p>
              <p className="mt-5 text-sm font-semibold text-highlight underline decoration-1 underline-offset-4 group-hover:decoration-2">
                Read this week&rsquo;s changes
              </p>
            </Link>
          </Reveal>
        )}
      </div>
    </section>
  );
}
