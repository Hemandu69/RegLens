import type { Metadata } from "next";
import Link from "next/link";
import { cache, Suspense } from "react";

import { OpenChatButton } from "@/components/ChatWidget";
import { Seal } from "@/components/Guilloche";
import { RecruiterSamples } from "@/components/RecruiterSamples";
import { api } from "@/lib/api";
import { formatDate, shortTitle } from "@/lib/format";

export const metadata: Metadata = {
  title: "How RegLens is built",
  description:
    "The engineering behind RegLens: paragraph-level parsing and versioning of RBI directions, hybrid retrieval, cited answers that abstain, a held-out evaluation and production hardening.",
};

const REPO = "https://github.com/Hemandu69/RegLens";
const code = (path: string) => `${REPO}/blob/main/${path}`;

type Metric = { key: string; label: string; value: number; at: string; git_sha: string };
type Stats = {
  documents_in_force: number;
  documents_repealed: number;
  paragraphs_in_force: number;
  paragraph_versions: number;
  chunks_indexed: number;
  approved_changes: number;
  answers_given: number;
  evals: Record<string, Metric[]>;
  ablation: { at: string; questions: number | null; modes: Record<string, { "recall@5": number; "mrr@5": number | null }> } | null;
  showcase: {
    versioned_paragraph: { document_id: number; paragraph_id: number; para_no: string; versions: number; title: string } | null;
    repealed_document: { document_id: number; title: string; withdrawn_on: string } | null;
  };
};

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;
const num = (v: number) => v.toLocaleString("en-IN");

export default function RecruiterPage() {
  return (
    <div className="mx-auto max-w-6xl px-5 pt-8 sm:px-8">
      <header className="max-w-3xl">
        <p className="text-sm text-ink-soft">For recruiters and engineers</p>
        <h1 className="mt-2 text-[clamp(2.2rem,5vw,3.6rem)] font-extrabold leading-[1.02] tracking-[-0.035em]">
          What I built, how it works, and how I know it works.
        </h1>
        <p className="reading mt-5 text-lg leading-relaxed text-ink-soft">
          RegLens reads the Reserve Bank of India&rsquo;s directions paragraph by paragraph and answers
          compliance questions with a citation on every sentence, or says the rules don&rsquo;t cover it.
          I built it end to end: scraping, parsing, versioning, retrieval, evaluation, the product and its
          deployment, on free tiers only.
        </p>
        <div className="mt-7 flex flex-wrap gap-3">
          <Link href="/" className="rounded-xl bg-stamp px-5 py-2.5 font-semibold text-white hover:bg-stamp-deep">
            Try RegLens
          </Link>
          <a href={REPO} target="_blank" rel="noreferrer" className="rounded-xl border border-ink/20 px-5 py-2.5 font-semibold text-ink hover:border-stamp hover:text-stamp">
            Read the source on GitHub
          </a>
          <a href="#tour" className="rounded-xl px-2 py-2.5 font-semibold text-guilloche underline decoration-1 underline-offset-4">
            Try it without signing in
          </a>
        </div>
      </header>

      <Suspense fallback={<Loading />}>
        <LiveNumbers />
      </Suspense>

      <nav aria-label="On this page" className="mt-8 flex flex-wrap gap-x-5 gap-y-2 text-sm">
        {JUMPS.map(([id, label]) => (
          <a key={id} href={`#${id}`} className="font-semibold text-ink-soft underline decoration-rule decoration-1 underline-offset-4 hover:text-stamp hover:decoration-stamp">
            {label}
          </a>
        ))}
      </nav>

      <section id="tour" aria-labelledby="tour-h" className="mt-20 scroll-mt-8">
        <h2 id="tour-h" className="text-[clamp(1.6rem,3vw,2.3rem)] font-extrabold tracking-[-0.03em]">
          Try it now, no sign-in
        </h2>
        <p className="mt-2 max-w-2xl text-ink-soft">
          Each link opens the live product on real RBI data. The chat buttons ask the question in the
          Ask RegLens panel at the bottom right of every page.
        </p>
        <Suspense fallback={<Tour />}>
          <TourWithLinks />
        </Suspense>
      </section>

      <section id="features" aria-labelledby="feat-h" className="mt-24 scroll-mt-8">
        <h2 id="feat-h" className="text-[clamp(1.6rem,3vw,2.3rem)] font-extrabold tracking-[-0.03em]">What&rsquo;s in RegLens</h2>
        <p className="mt-2 max-w-2xl text-ink-soft">Everything the product does today, grouped by who it&rsquo;s for.</p>
        <div className="mt-8 grid gap-x-10 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((g) => (
            <div key={g.title} className="border-t-2 border-ink pt-4">
              <h3 className="text-lg font-bold">{g.title}</h3>
              <p className="text-sm text-ink-faint">{g.who}</p>
              <ul className="mt-3 space-y-2 text-[0.95rem] leading-snug text-ink-soft">
                {g.items.map((it) => (
                  <li key={it} className="border-l-2 border-rule pl-3">{it}</li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </section>

      <section id="signed-in" aria-labelledby="si-h" className="mt-24 scroll-mt-8">
        <h2 id="si-h" className="text-[clamp(1.6rem,3vw,2.3rem)] font-extrabold tracking-[-0.03em]">Behind the sign-in, shown with sample data</h2>
        <p className="mt-2 max-w-2xl text-ink-soft">
          Team features need an account, so here they are with a made-up company. The home panel and
          review progress are the real components; nothing here is a customer&rsquo;s data.
        </p>
        <RecruiterSamples />
      </section>

      <section id="how" aria-labelledby="how-h" className="mt-24 scroll-mt-8">
        <h2 id="how-h" className="text-[clamp(1.6rem,3vw,2.3rem)] font-extrabold tracking-[-0.03em]">How it works</h2>
        <div className="mt-8 grid gap-12 lg:grid-cols-2">
          <Flow title="A question becomes a cited answer" steps={ANSWER_FLOW} />
          <Flow title="An RBI change reaches your inbox" steps={CHANGE_FLOW} />
        </div>
        <h3 className="mt-16 text-xl font-bold">The architecture</h3>
        <p className="mt-1 max-w-2xl text-ink-soft">
          Four services, one Postgres. No queues or microservices: each piece is small enough to read in an afternoon.
        </p>
        <Pipeline />
      </section>

      <section id="decisions" aria-labelledby="dec-h" className="mt-24 scroll-mt-8">
        <h2 id="dec-h" className="text-[clamp(1.6rem,3vw,2.3rem)] font-extrabold tracking-[-0.03em]">Decisions worth asking me about</h2>
        <dl className="mt-8 grid gap-x-12 gap-y-9 md:grid-cols-2">
          {DECISIONS.map((d) => (
            <div key={d.title} className="border-t border-rule pt-4">
              <dt className="text-lg font-bold leading-snug">{d.title}</dt>
              <dd className="mt-2 leading-relaxed text-ink-soft">
                {d.body}{" "}
                <a href={code(d.path)} target="_blank" rel="noreferrer" className="whitespace-nowrap text-guilloche underline decoration-1 underline-offset-4">
                  Read the code
                </a>
              </dd>
            </div>
          ))}
        </dl>
      </section>

      <section id="quality" aria-labelledby="q-h" className="mt-24 scroll-mt-8">
        <h2 id="q-h" className="text-[clamp(1.6rem,3vw,2.3rem)] font-extrabold tracking-[-0.03em]">Measured, not assumed</h2>
        <p className="mt-2 max-w-2xl text-ink-soft">
          Questions are split 60/40 before any tuning. Everything is tuned on the development set; the
          held-out set is written separately and run once per release. A retrieval gate in CI blocks
          merges that make search worse.
        </p>
        <Suspense fallback={<Loading />}>
          <Quality />
        </Suspense>
      </section>

      <section id="stack" aria-labelledby="stack-h" className="mt-24 scroll-mt-8 border-t border-rule pt-8">
        <h2 id="stack-h" className="text-xl font-bold">Stack</h2>
        <dl className="mt-4 grid gap-x-10 gap-y-3 text-[0.95rem] sm:grid-cols-[10rem_minmax(0,1fr)]">
          {STACK.map(([k, v]) => (
            <div key={k} className="contents">
              <dt className="font-semibold text-ink">{k}</dt>
              <dd className="text-ink-soft">{v}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="mt-20 flex flex-wrap items-center justify-between gap-6 rounded-2xl border border-ink/15 bg-sheet p-7 sm:p-9">
        <div>
          <p className="text-2xl font-extrabold tracking-[-0.02em]">Built by Hemendu Tapraniya</p>
          <p className="mt-1 text-ink-soft">Happy to walk through any part of it, from the parser to the evaluation.</p>
        </div>
        <div className="flex flex-wrap gap-3">
          <a href={REPO} target="_blank" rel="noreferrer" className="rounded-xl bg-ink px-5 py-2.5 font-semibold text-paper hover:bg-ink-soft">GitHub</a>
          <Link href="/#contact" className="rounded-xl border border-ink/20 px-5 py-2.5 font-semibold text-ink hover:border-stamp hover:text-stamp">Send me a message</Link>
        </div>
      </section>
    </div>
  );
}

function Loading() {
  return (
    <div className="mt-10 flex items-center gap-3 text-ink-soft" role="status">
      <Seal size={32} className="turning text-guilloche" /> Reading the live numbers…
    </div>
  );
}

// One request per page view, shared by every section that needs it.
const getStats = cache(async (): Promise<Stats | null> => api<Stats>("/stats").catch(() => null));

async function LiveNumbers() {
  const s = await getStats();
  if (!s) return null;
  const items: [string, string, string][] = [
    [num(s.paragraphs_in_force), "paragraphs in force", "each one citable on its own"],
    [num(s.paragraph_versions), "paragraph versions", "older wording kept with its dates"],
    [num(s.approved_changes), "amendments applied", "every one approved by a person"],
    [num(s.documents_repealed), "repealed documents handled", "used only for earlier dates"],
    [num(s.answers_given), "questions answered", "or declined when not covered"],
  ];
  return (
    <dl className="mt-14 grid grid-cols-2 gap-x-6 gap-y-8 border-y border-rule py-8 sm:grid-cols-3 lg:grid-cols-5">
      {items.map(([n, label, note]) => (
        <div key={label}>
          <dt className="sr-only">{label}</dt>
          <dd>
            <span className="figures block text-[clamp(1.8rem,3vw,2.4rem)] font-extrabold leading-none tracking-[-0.03em] text-ink">{n}</span>
            <span className="mt-2 block font-semibold text-ink">{label}</span>
            <span className="block text-sm text-ink-faint">{note}</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}

type Step = { title: string; body: string; href?: string; cta?: string; chat?: string };

function steps(s: Stats | null): Step[] {
  const v = s?.showcase.versioned_paragraph;
  const r = s?.showcase.repealed_document;
  return [
    {
      title: "Ask a real compliance question",
      body: "Every sentence of the answer carries the paragraph it came from. Hover a citation to see the source on the right.",
      href: `/?q=${encodeURIComponent("How often must an NBFC update KYC for high-risk customers?")}`,
      cta: "Open with the question filled in",
    },
    {
      title: "Chat with it, like the Slack command",
      body: "Type a question, or /reglens and a question, in the chat on any page. Same pipeline: the paragraphs in force are found, the model writes only from them, and every citation is checked before you see a word. The chat shows each stage as it happens.",
      chat: "/reglens how long must KYC records be kept?",
      cta: "Ask in the chat",
    },
    {
      title: "Watch it decline",
      body: "Ask something the RBI directions don't cover. RegLens says so instead of guessing: out-of-scope questions are declined 100% of the time on both test sets.",
      chat: "What is the GST rate on gold jewellery?",
      cta: "Ask an out-of-scope question",
    },
    {
      title: "Ask about the past",
      body: "Set “Rules in force on” to 1 October 2025 and ask about the cooling-off period on digital loans: the answer cites the repealed 2025 Digital Lending Directions, while today’s cites the rules that replaced them.",
      href: `/?q=${encodeURIComponent("What is the minimum cooling-off period on a digital loan?")}`,
      cta: "Try both dates",
    },
    {
      title: "See a paragraph’s history",
      body: v
        ? `Paragraph ${v.para_no} of the ${shortTitle(v.title)} has ${v.versions} versions, each with the dates it was in force and the change that produced it.`
        : "Click any paragraph number in a direction to see every version of it and the change that produced each.",
      href: v ? `/documents/${v.document_id}?para=${v.paragraph_id}` : "/coverage",
      cta: "Open the history",
    },
    {
      title: "See how a repeal is handled",
      body: r
        ? `RBI repealed the ${shortTitle(r.title)} on ${formatDate(r.withdrawn_on)}. RegLens keeps it for questions about earlier dates and never uses it after.`
        : "Repealed directions stay available for earlier dates and are never used after the repeal.",
      href: r ? `/documents/${r.document_id}` : "/coverage",
      cta: "Open the repealed direction",
    },
    {
      title: "Check a policy against every requirement",
      body: "Paste a policy (or load the example) and see each RBI requirement in force marked covered, partly covered or missing, beside the closest passage. Compared by meaning in memory: never stored, never sent to an AI model.",
      href: "/gap-check",
      cta: "Open the gap check",
    },
    {
      title: "Browse what's covered",
      body: "Every direction RegLens holds, its paragraph count, when it was last amended and what replaced it. Each direction opens paragraph by paragraph, with links to rbi.org.in.",
      href: "/coverage",
      cta: "Open coverage",
    },
    {
      title: "Read the weekly digest",
      body: "What changed this week for each kind of business, built only from reviewed changes. The same digest goes out by email on Mondays and as an RSS feed.",
      href: "/digest",
      cta: "Open the digest",
    },
    {
      title: "Subscribe without an account",
      body: "The RSS feed lists approved changes as they land; the sitemap and a designed 404 page are there too.",
      href: "/feed.xml",
      cta: "Open the RSS feed",
    },
    {
      title: "Share, follow and track (sign in)",
      body: "Share any cited answer as a public page with a link preview, follow paragraphs to get an email when a reviewed change lands, and track obligations with your team. The next section shows these with sample data.",
      href: "#signed-in",
      cta: "See them with sample data",
    },
  ];
}

function Tour({ stats = null }: { stats?: Stats | null }) {
  return (
    <ol className="mt-8 divide-y divide-rule border-y border-rule">
      {steps(stats).map((st, i) => (
        <li key={st.title} className="grid gap-x-6 gap-y-2 py-6 sm:grid-cols-[3.5rem_minmax(0,1fr)_auto] sm:items-baseline">
          <span className="figures text-3xl font-extrabold text-stamp">{i + 1}</span>
          <div>
            <p className="text-lg font-bold">{st.title}</p>
            <p className="mt-1 max-w-2xl leading-relaxed text-ink-soft">{st.body}</p>
          </div>
          {st.chat ? (
            <OpenChatButton question={st.chat}>{st.cta}</OpenChatButton>
          ) : st.href?.startsWith("#") || st.href?.endsWith(".xml") ? (
            <a href={st.href} className="whitespace-nowrap font-semibold text-guilloche underline decoration-1 underline-offset-4">
              {st.cta}
            </a>
          ) : st.href ? (
            <Link href={st.href} className="whitespace-nowrap font-semibold text-guilloche underline decoration-1 underline-offset-4">
              {st.cta}
            </Link>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

async function TourWithLinks() {
  return <Tour stats={await getStats()} />;
}

async function Quality() {
  const s = await getStats();
  if (!s) return null;
  const splits = [
    ["dev", "Development set (used for tuning)"],
    ["heldout", "Held-out set (never tuned on)"],
  ].filter(([k]) => s.evals[k]?.length);
  const modes = s.ablation?.modes;
  return (
    <div className="mt-8 grid gap-10 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[30rem] border-collapse text-left">
          <caption className="sr-only">Evaluation results</caption>
          <thead>
            <tr className="border-b border-rule text-sm text-ink-soft">
              <th scope="col" className="py-2 pr-4 font-semibold">Metric</th>
              {splits.map(([k, label]) => (
                <th key={k} scope="col" className="px-3 py-2 text-right font-semibold">{label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(s.evals.dev ?? s.evals.heldout ?? []).map((m) => (
              <tr key={m.key} className="border-b border-rule last:border-0">
                <th scope="row" className="py-3 pr-4 font-normal text-ink">{m.label}</th>
                {splits.map(([k]) => {
                  const v = s.evals[k]?.find((x) => x.key === m.key);
                  return (
                    <td key={k} className="figures px-3 py-3 text-right font-semibold">
                      {v ? pct(v.value) : "–"}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-3 text-sm text-ink-faint">
          Latest runs, each tied to the commit it measured. Abstention metrics count questions the
          directions don&rsquo;t cover: RegLens should decline them.
        </p>
      </div>
      {modes && (
        <figure>
          <figcaption className="font-semibold">Which search finds the right paragraph?</figcaption>
          <p className="text-sm text-ink-faint">
            Recall@5 on {s.ablation?.questions ?? "the"} development questions, {formatDate(s.ablation?.at.slice(0, 10) ?? null)}
          </p>
          <div className="mt-4 space-y-3">
            {(
              [
                ["vector", "Embeddings only"],
                ["fts", "Keywords only (BM25-style)"],
                ["hybrid", "Hybrid, fused with RRF"],
              ] as const
            ).map(([k, label]) => {
              const v = modes[k]?.["recall@5"] ?? 0;
              return (
                <div key={k}>
                  <div className="flex justify-between text-sm">
                    <span className="text-ink">{label}</span>
                    <span className="figures font-semibold">{pct(v)}</span>
                  </div>
                  <div className="mt-1 h-2.5 rounded-full bg-rule">
                    <div className={`h-2.5 rounded-full ${k === "hybrid" ? "bg-stamp" : "bg-guilloche/70"}`} style={{ width: `${v * 100}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
          <p className="mt-4 text-sm leading-relaxed text-ink-soft">
            Keywords alone trail well behind on paraphrased questions. Embeddings alone and hybrid
            land within a question or two of each other, which is noise at this sample size, so both
            are shown rather than the flattering one.
          </p>
        </figure>
      )}
    </div>
  );
}

function Pipeline() {
  // Short lines on purpose: SVG text doesn't wrap, and each box fits about 22 characters.
  const boxes = [
    { title: "rbi.org.in", lines: ["RSS + direction pages", "robots.txt, 3 s apart"] },
    { title: "Ingest worker", lines: ["split at RBI numbering", "amendments → versions", "embeddings (ONNX)"] },
    { title: "PostgreSQL", lines: ["pgvector + full text", "versions by date", "row-level security"] },
    { title: "FastAPI", lines: ["hybrid search (RRF)", "free LLM fallback", "every claim checked"] },
    { title: "Next.js", lines: ["cited answers, tracker", "share + follow alerts", "signed calls, CSP"] },
  ];
  const W = 176;
  const STEP = 200;
  return (
    <div className="mt-8 overflow-x-auto rounded-2xl border border-ink/10 bg-sheet p-5">
      <svg
        viewBox="0 0 980 270"
        className="min-w-[46rem]"
        role="img"
        aria-labelledby="pipe-t"
        style={{ fontFamily: "var(--font-schibsted), system-ui, sans-serif" }}
      >
        <title id="pipe-t">RBI website to ingest worker to PostgreSQL to FastAPI to Next.js, with GitHub Actions running the daily import and a human review step before changes are used.</title>
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0 0 L10 5 L0 10 z" fill="var(--stamp)" />
          </marker>
        </defs>
        {boxes.map((b, i) => (
          <g key={b.title} transform={`translate(${i * STEP},20)`}>
            <rect width={W} height="120" rx="12" fill="var(--paper)" stroke="var(--ink)" strokeOpacity="0.25" />
            <text x="14" y="30" fontSize="15" fontWeight="800" fill="var(--ink)">{b.title}</text>
            {b.lines.map((l, j) => (
              <text key={l} x="14" y={56 + j * 20} fontSize="11.5" fill="var(--ink-soft)">{l}</text>
            ))}
            {i < boxes.length - 1 && (
              <line x1={W + 3} y1="60" x2={STEP - 4} y2="60" stroke="var(--stamp)" strokeWidth="2" markerEnd="url(#arrow)" />
            )}
          </g>
        ))}
        <line x1={STEP + W / 2} y1="140" x2={STEP + W / 2} y2="176" stroke="var(--guilloche)" strokeWidth="1.5" strokeDasharray="3 4" />
        <g transform="translate(200,178)">
          <rect width="376" height="72" rx="10" fill="none" stroke="var(--guilloche)" strokeDasharray="5 5" />
          <text x="14" y="25" fontSize="12.5" fontWeight="700" fill="var(--guilloche)">Human review queue</text>
          <text x="14" y="45" fontSize="11.5" fill="var(--ink-soft)">amendments and obligations wait here;</text>
          <text x="14" y="61" fontSize="11.5" fill="var(--ink-soft)">nothing unreviewed reaches users</text>
        </g>
        <g transform="translate(600,178)">
          <rect width="376" height="72" rx="10" fill="none" stroke="var(--ink)" strokeOpacity="0.3" strokeDasharray="5 5" />
          <text x="14" y="25" fontSize="12.5" fontWeight="700" fill="var(--ink)">GitHub Actions</text>
          <text x="14" y="45" fontSize="11.5" fill="var(--ink-soft)">CI and the retrieval quality gate</text>
          <text x="14" y="61" fontSize="11.5" fill="var(--ink-soft)">daily import, Monday digest, keep-alive</text>
        </g>
      </svg>
    </div>
  );
}

function Flow({ title, steps }: { title: string; steps: [string, string][] }) {
  return (
    <div>
      <h3 className="text-xl font-bold">{title}</h3>
      <ol className="mt-4 border-l-2 border-stamp/30">
        {steps.map(([head, body], i) => (
          <li key={head} className="relative pb-5 pl-7 last:pb-0">
            <span className="figures absolute -left-[0.8rem] top-0 flex h-6 w-6 items-center justify-center rounded-full bg-stamp text-xs font-bold text-white">
              {i + 1}
            </span>
            <p className="font-semibold leading-6 text-ink">{head}</p>
            <p className="mt-0.5 text-[0.95rem] leading-relaxed text-ink-soft">{body}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}

const JUMPS: [string, string][] = [
  ["tour", "Try it"],
  ["features", "Features"],
  ["signed-in", "Team features"],
  ["how", "How it works"],
  ["decisions", "Decisions"],
  ["quality", "Evaluation"],
  ["stack", "Stack"],
];

const FEATURES = [
  {
    title: "Ask",
    who: "Anyone, no account",
    items: [
      "Cited answers: every sentence links to its paragraph, or “not covered”",
      "Answers stream in stages: sources found, drafting, checking",
      "Ask about any past date; repealed rules apply only before their repeal",
      "Narrow by business: bank, NBFC, payment aggregator, PPI issuer",
      "A chat on every page, and /reglens in the chat or in Slack",
    ],
  },
  {
    title: "Read",
    who: "Anyone, no account",
    items: [
      "Every direction split at RBI’s own numbering, paragraph by paragraph",
      "Each paragraph’s versions with dates, shown as a redline",
      "Coverage page: what’s held, what replaced what",
      "Weekly digest per business type, RSS feed, sitemap",
    ],
  },
  {
    title: "Check a policy",
    who: "Anyone, no account",
    items: [
      "Paste a policy: each requirement in force marked covered, partly or missing",
      "The closest passage of your policy shown beside each requirement",
      "Compared in memory by meaning: never stored, never sent to an LLM",
    ],
  },
  {
    title: "Track",
    who: "Signed-in teams",
    items: [
      "Obligations tracker per organisation: status, owner, due date, notes",
      "Recurring duties (“every six months”) read from the paragraph itself",
      "Private calendar feed (iCalendar) and CSV export",
      "Notes encrypted at rest; teams isolated by row-level security",
    ],
  },
  {
    title: "Stay informed",
    who: "Signed-in members",
    items: [
      "Follow a paragraph; one email when a reviewed change to it lands",
      "Home panel: this week’s changes, what’s due, tracker at a glance",
      "Shareable answer pages with link previews",
      "Monday digest email; invites to the team by email",
    ],
  },
  {
    title: "Review and run",
    who: "Admins",
    items: [
      "Review queues for amendments and obligations, chapter by chapter",
      "Import health, index freshness and answer times on /admin",
      "Daily RBI import, Monday digest, keep-alive on GitHub Actions",
      "Retrieval quality gate on every pull request",
    ],
  },
];

const ANSWER_FLOW: [string, string][] = [
  ["Filter by date and business", "Only paragraph versions in force on the chosen date, for the chosen kind of business, can be used. Superseded text is never a candidate."],
  ["Search two ways", "pgvector embeddings for meaning and Postgres full text for exact terms like “V-CIP”, merged by reciprocal rank fusion. Rare abbreviations are spelled out in the index."],
  ["Decline early", "If nothing is close enough, the answer is “not covered” and no model is called."],
  ["Draft from the paragraphs only", "A free LLM gets the top paragraphs and their sibling clauses, and must return claims tagged with the labels of the paragraphs they rest on."],
  ["Check every claim", "Each label must be a retrieved paragraph and each number must appear in its source. Failing claims are dropped; if none survive, RegLens declines."],
  ["Show the sources", "The answer arrives with the cited paragraphs, their dates, later amendments and a link to rbi.org.in."],
];

const CHANGE_FLOW: [string, string][] = [
  ["RBI publishes", "The daily job reads RBI’s notification feeds politely (robots.txt, 3 seconds apart) and downloads new circulars."],
  ["Parse and link", "The circular is split into paragraphs; phrases like “paragraph 38 shall be substituted” are matched to the paragraph they change."],
  ["Review", "A person approves every amendment. Obligations get a rule check that settles plain duties and non-duties with a recorded reason; borderline ones wait for a person. Nothing undecided changes a version or reaches a team."],
  ["A new version", "Approval writes a new paragraph version with its effective date; the old one stays for questions about earlier dates."],
  ["Teams hear about it", "Followers get one email, trackers flag the row as changed, the digest and RSS feed pick it up."],
];

const DECISIONS = [
  {
    title: "Every sentence cites a paragraph, or RegLens declines",
    body: "The model must tag each claim with source labels; a validator checks every label exists and every number appears in the cited text. Anything unsupported is dropped, and if nothing survives, the answer is “not covered”.",
    path: "core/src/reglens_core/answering/validate.py",
  },
  {
    title: "Paragraph-level versions, so you can ask about any date",
    body: "Each direction is split at RBI’s own numbering (5(1)(ii), 38(d)). Amendments become new versions with effective dates, so “rules in force on 1 Oct 2025” is a filter, not a guess.",
    path: "core/src/reglens_core/amendments/review.py",
  },
  {
    title: "Real regulatory churn, handled",
    body: "On 28 Nov 2025 RBI repealed 9,445 circulars, including the KYC and Digital Lending directions RegLens covered. A corrections layer records repeals by official URL; repealed text stays for earlier dates and is never used after.",
    path: "ingest/src/reglens_ingest/corrections.py",
  },
  {
    title: "Hybrid search with measured trade-offs",
    body: "pgvector embeddings and a BM25-style full-text score fused with weighted reciprocal rank fusion; the weight was tuned on the dev set only. A cross-encoder reranker is built in but off in production, where memory is capped at 512 MB.",
    path: "core/src/reglens_core/retrieval/search.py",
  },
  {
    title: "A parser that respects legal numbering",
    body: "A label stack tells (i) the roman numeral from (i) the letter after (h), keeps lists as siblings, and resets on chapters. Parser changes are diffed across every stored document before release.",
    path: "ingest/src/reglens_ingest/parse/assemble.py",
  },
  {
    title: "Teams can’t see each other’s data",
    body: "Postgres row-level security scopes trackers and question history per organisation; the API runs those queries as a restricted role, and the web server signs every call with an HMAC token.",
    path: "core/src/reglens_core/db/session.py",
  },
  {
    title: "Exactly-once change alerts",
    body: "Following a paragraph emails you when a reviewed change is approved. Alerts are claimed with row locks, so the API and the daily job can both run without double-sending.",
    path: "core/src/reglens_core/watch.py",
  },
  {
    title: "Production on free tiers, hardened",
    body: "ONNX embeddings fit Render’s 512 MB; a fallback chain spreads load over free LLM tiers; notes are AES-GCM encrypted at rest; strict CSP, rate limits and signed requests keep the API closed.",
    path: "core/src/reglens_core/crypto.py",
  },
  {
    title: "A gap check that never keeps your policy",
    body: "Policies are split into passages, embedded in memory and compared with every requirement in force by cosine similarity; thresholds were set by hand-checking real matches. No LLM, no storage, and requirement vectors are cached as float32 to stay inside 512 MB.",
    path: "core/src/reglens_core/gapcheck.py",
  },
  {
    title: "A rule check for 2,000 extracted obligations",
    body: "Reviewing every extracted duty by hand didn’t scale, so a rule check approves clear duties (“shall”, “must”, instructions) and rejects scope, definition and permission clauses, recording why. Conditional permissions go to a person. A recheck corrects earlier rule decisions when a rule improves, and never touches a person’s.",
    path: "core/src/reglens_core/triage.py",
  },
  {
    title: "A chatbot that can’t make things up",
    body: "The chat and the Slack command reuse the answer pipeline rather than a free-form model, so nothing unchecked is shown. Slack requests are HMAC-verified with a five-minute replay window, and replies only go to hooks.slack.com.",
    path: "api/src/reglens_api/routes_slack.py",
  },
  {
    title: "Search that knows RBI’s abbreviations",
    body: "Definitions like “Video based Customer Identification Process (V-CIP)” are read from the directions and rare abbreviations spelled out in the index; spelling out common ones lowered recall, so they’re left alone. Sibling clauses give the model the whole list.",
    path: "core/src/reglens_core/retrieval/acronyms.py",
  },
];

const STACK: [string, string][] = [
  ["Backend", "Python 3.12, FastAPI, SQLAlchemy 2, Alembic, uv workspace"],
  ["Data", "PostgreSQL 17 (Neon), pgvector, full-text search, row-level security"],
  ["Retrieval", "fastembed / ONNX (bge-small), RRF fusion, optional cross-encoder reranker"],
  ["LLMs", "Gemini, Groq and OpenRouter free tiers behind one fallback chain"],
  ["Frontend", "Next.js 16 (cache components, server actions), React 19, Tailwind, Auth.js"],
  ["Ops", "Render, Vercel, GitHub Actions (CI, quality gate, scheduler), Resend email"],
  ["Integrations", "Slack slash command (signature-checked, replay-protected), iCalendar feeds, RSS"],
  ["Testing", "pytest against real Postgres, a dev and a held-out question set, CI retrieval gate"],
];
