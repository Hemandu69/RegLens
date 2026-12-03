"use client";

import Link from "next/link";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { Answer } from "@/components/Answer";
import { Seal } from "@/components/Guilloche";
import { LensMascot, TiedFile } from "@/components/Illustrations";
import { askStreaming, type Stage } from "@/lib/askStream";
import { COVERAGE, parseCommand } from "@/lib/command";
import type { GuideTopic } from "@/lib/guide";
import { todayIso } from "@/lib/format";
import { BUSINESS_TYPES, type AskResult, type BusinessType, type Source } from "@/lib/types";

// Suggested questions by topic. Choosing one also sets "Your business", so the answer is
// filtered to the rules that bind that kind of entity.
const TOPICS: { id: string; label: string; business: BusinessType | ""; questions: string[] }[] = [
  {
    id: "kyc",
    label: "KYC",
    business: "",
    questions: [
      "How long must customer identification records be kept?",
      "What is the maximum balance in a small account?",
      "What does V-CIP mean?",
    ],
  },
  {
    id: "lending",
    label: "Digital lending",
    business: "digital_lender",
    questions: [
      "What is the cooling-off period for a digital loan?",
      "Can a digital loan be paid into the lending service provider's account?",
      "Where must digital lending data be stored?",
    ],
  },
  {
    id: "pa",
    label: "Payment aggregators",
    business: "payment_aggregator",
    questions: [
      "What net worth does a payment aggregator need?",
      "Does a bank need RBI authorisation to act as a payment aggregator?",
      "What is the per-transaction limit for cross-border payment aggregators?",
    ],
  },
  {
    id: "conduct",
    label: "Fair conduct",
    business: "digital_lender",
    questions: [
      "What is a Key Fact Statement?",
      "Within how many days must an NBFC answer a loan transfer request?",
      "What recovery practices must an NBFC avoid?",
    ],
  },
  {
    id: "outsourcing",
    label: "Outsourcing",
    business: "",
    questions: [
      "Does outsourcing reduce an NBFC's responsibility for the activity?",
      "What audit rights must an NBFC keep over a service provider?",
      "Who files suspicious transaction reports for outsourced activities?",
    ],
  },
  {
    id: "fraud",
    label: "Fraud risk",
    business: "",
    questions: [
      "Must an NBFC disclose fraud amounts in its financial statements?",
      "How often must the Board review the fraud risk management policy?",
      "Which NBFCs need an early warning signals framework?",
    ],
  },
  {
    id: "ppi",
    label: "Wallets (PPIs)",
    business: "ppi_issuer",
    questions: [
      "How much can be loaded into a small PPI each month?",
      "What is the maximum value of a gift card PPI?",
      "Can cash be withdrawn from a small PPI?",
    ],
  },
];

type State =
  | { kind: "idle" }
  | { kind: "asking"; question: string; stage: Stage; sources: Source[] }
  | { kind: "done"; result: AskResult }
  | { kind: "error"; message: string }
  | { kind: "about" }
  | { kind: "guide"; topic: GuideTopic };

const noSubscription = () => () => {};
// A link like /?q=... fills in the question (never sends it: a link mustn't spend quota).
const linkedQuestion = () => (new URLSearchParams(window.location.search).get("q") ?? "").slice(0, 1000);

const TYPED = [
  "within how many days must a customer's local address be verified?",
  "how long must customer identification records be kept?",
  "what is the maximum balance in a small account?",
  "can V-CIP be used for a non-resident customer?",
];
const STATIC_PLACEHOLDER = `For example: ${TYPED[0]}`;

/** Types example questions into the empty box's placeholder, one after another. Pauses
 *  while the box has focus or text; static with reduced motion. */
function useTypedPlaceholder(active: boolean): string {
  const [text, setText] = useState(STATIC_PLACEHOLDER);
  useEffect(() => {
    if (!active || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let q = 0;
    let i = 0;
    let deleting = false;
    let timer: ReturnType<typeof setTimeout>;
    const step = () => {
      const full = TYPED[q];
      if (!deleting) {
        i += 1;
        setText(`For example: ${full.slice(0, i)}`);
        if (i === full.length) {
          deleting = true;
          timer = setTimeout(step, 2200);
          return;
        }
        timer = setTimeout(step, 34 + Math.random() * 40);
      } else {
        i = Math.max(0, i - 3);
        setText(`For example: ${full.slice(0, i)}`);
        if (i === 0) {
          deleting = false;
          q = (q + 1) % TYPED.length;
          timer = setTimeout(step, 400);
          return;
        }
        timer = setTimeout(step, 18);
      }
    };
    timer = setTimeout(step, 1600);
    return () => clearTimeout(timer);
  }, [active]);
  return active ? text : STATIC_PLACEHOLDER;
}

export function AskPanel() {
  const linked = useSyncExternalStore(noSubscription, linkedQuestion, () => "");
  const [typed, setQuestion] = useState<string | null>(null);
  const question = typed ?? linked;
  // "Today" is read only in the browser: a prerendered page mustn't freeze a date.
  // The server snapshot is "", so the date field fills in on hydration.
  const today = useSyncExternalStore(noSubscription, todayIso, () => "");
  // Empty means "today"; a picked date is kept as typed.
  const [picked, setPicked] = useState("");
  const asOf = picked || today;
  const [business, setBusiness] = useState("");
  const [topic, setTopic] = useState(TOPICS[0].id);
  const current = TOPICS.find((t) => t.id === topic) ?? TOPICS[0];
  const [state, setState] = useState<State>({ kind: "idle" });
  const resultRef = useRef<HTMLDivElement>(null);
  const [focused, setFocused] = useState(false);
  const placeholder = useTypedPlaceholder(!focused && question === "" && state.kind !== "asking");

  async function ask(text: string, businessType: string = business) {
    if (text.trim().length < 3) return;
    // "/reglens nbfc: …" works here too; questions about RegLens itself get the coverage list,
    // and how-to questions ("how do I subscribe?") the matching guide.
    const cmd = parseCommand(text);
    if (cmd.kind === "guide") {
      setState({ kind: "guide", topic: cmd.topic });
      return;
    }
    if (cmd.kind !== "ask") {
      setState({ kind: "about" });
      return;
    }
    const q = cmd.question;
    if (cmd.business) businessType = cmd.business;
    setState({ kind: "asking", question: q, stage: "searching", sources: [] });
    const finish = (result: AskResult) => {
      setState({ kind: "done", result });
      requestAnimationFrame(() => resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    };
    await askStreaming(
      { question: q, as_of: asOf && asOf !== today ? asOf : null, business_type: businessType || null },
      {
        sources: (sources) => setState((s) => (s.kind === "asking" ? { ...s, sources } : s)),
        stage: (stage) => setState((s) => (s.kind === "asking" ? { ...s, stage } : s)),
        answer: finish,
        error: (message) => setState({ kind: "error", message }),
      },
    );
  }

  return (
    <>
      <section className="relative mx-auto mt-10 max-w-6xl px-5 sm:px-8" aria-label="Ask a question">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void ask(question);
          }}
          className="max-w-3xl rounded-2xl border border-ink/15 bg-sheet/95 p-2 shadow-[0_1px_0_rgb(30_42_58/0.06),0_24px_48px_-28px_rgb(30_42_58/0.35)] backdrop-blur-sm"
        >
          <label htmlFor="question" className="sr-only">
            Your question
          </label>
          <span id="question-hint" className="sr-only">
            Ask about RBI rules on KYC, digital lending, payment aggregators, prepaid instruments,
            fair conduct, outsourcing or fraud risk.
          </span>
          <textarea
            id="question"
            aria-describedby="question-hint"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void ask(question);
              }
            }}
            rows={2}
            maxLength={1000}
            placeholder={placeholder}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            className="block min-h-[6.5rem] w-full resize-none rounded-xl bg-transparent px-4 pb-2 pt-4 text-lg sm:min-h-0 leading-snug text-ink placeholder:text-ink-faint focus:outline-none"
          />
          <div className="flex flex-wrap items-end gap-3 border-t border-rule px-3 pb-1 pt-3">
            <label className="flex flex-col gap-1 text-sm text-ink-soft">
              Rules in force on
              <input
                type="date"
                value={asOf}
                max={today || undefined}
                min="2000-01-01"
                onChange={(e) => setPicked(e.target.value)}
                aria-label="Rules in force on"
                className="figures rounded-lg border border-rule bg-paper px-3 py-2 text-[0.95rem] text-ink"
              />
            </label>
            <label className="flex flex-col gap-1 text-sm text-ink-soft">
              Your business
              <select
                value={business}
                onChange={(e) => setBusiness(e.target.value)}
                className="rounded-lg border border-rule bg-paper px-3 py-2 text-[0.95rem] text-ink"
              >
                <option value="">Any regulated entity</option>
                {BUSINESS_TYPES.map((b) => (
                  <option key={b.value} value={b.value}>
                    {b.label}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="submit"
              disabled={state.kind === "asking" || question.trim().length < 3}
              className="ml-auto rounded-xl bg-stamp px-6 py-3 font-semibold text-white transition-colors hover:bg-stamp-deep disabled:cursor-not-allowed disabled:opacity-45"
            >
              {state.kind === "asking" ? "Reading…" : "Ask RegLens"}
            </button>
          </div>
        </form>

        <div className="mt-6 max-w-3xl">
          <div role="tablist" aria-label="Suggested questions by topic" className="flex flex-wrap gap-1.5">
            {TOPICS.map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={topic === t.id}
                aria-controls="suggested"
                onClick={() => setTopic(t.id)}
                className={`rounded-lg px-3 py-1.5 text-sm font-semibold transition-colors ${
                  topic === t.id ? "bg-ink text-paper" : "text-ink-soft hover:bg-ink/5 hover:text-ink"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
          <div id="suggested" role="tabpanel" className="mt-3 flex flex-wrap gap-2" aria-label="Suggested questions">
            {current.questions.map((ex) => (
              <button
                key={ex}
                type="button"
                onClick={() => {
                  setQuestion(ex);
                  setBusiness(current.business);
                  void ask(ex, current.business);
                }}
                className="rounded-full border border-ink/15 bg-paper/80 px-3.5 py-1.5 text-left text-sm text-ink-soft transition-colors hover:border-guilloche hover:text-ink"
              >
                {ex}
              </button>
            ))}
          </div>
          <p className="mt-4 text-sm text-ink-soft">
            Have a whole policy?{" "}
            <a href="/gap-check" className="font-semibold text-guilloche underline decoration-1 underline-offset-4">
              Check it against every requirement
            </a>
            . Or chat from any page: press <strong className="text-ink">Ask RegLens</strong> at the bottom
            right and type a question, or <code className="rounded bg-sheet px-1 text-[0.85em]">/reglens</code> and a question as in Slack.
          </p>
        </div>
      </section>

      <div ref={resultRef} className="relative mx-auto mt-14 max-w-6xl scroll-mt-6 px-5 sm:px-8" aria-live="polite">
        {state.kind === "idle" && <Waiting />}
        {state.kind === "asking" && <Reading question={state.question} stage={state.stage} sources={state.sources} />}
        {state.kind === "error" && (
          <div role="alert" className="redtape-edge max-w-3xl rounded-r-xl bg-sheet px-5 py-4 text-ink">
            {state.message}
          </div>
        )}
        {state.kind === "about" && (
          <div role="status" className="max-w-3xl rounded-2xl border border-ink/10 bg-sheet px-6 py-5 text-ink">
            <p className="font-semibold">RegLens answers questions about these RBI directions, with every line cited:</p>
            <ul className="mt-3 space-y-1.5 text-ink-soft">
              {COVERAGE.map((c) => (
                <li key={c} className="border-l-2 border-rule pl-3">{c}</li>
              ))}
            </ul>
            <p className="mt-4 text-sm text-ink-soft">
              Ask a question about any of them, for example &ldquo;How long must KYC records be kept?&rdquo;.
              Start with <code>nbfc:</code>, <code>bank:</code>, <code>pa:</code> or <code>ppi:</code> to narrow it.{" "}
              <Link href="/coverage" className="text-guilloche underline decoration-1 underline-offset-4">
                See every direction and its dates
              </Link>
            </p>
          </div>
        )}
        {state.kind === "guide" && (
          <div role="status" className="max-w-3xl rounded-2xl border border-ink/10 bg-sheet px-6 py-5 text-ink">
            <p className="font-semibold">{state.topic.title}</p>
            <p className="mt-2 whitespace-pre-line leading-relaxed text-ink-soft">{state.topic.answer}</p>
            <p className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-sm">
              {state.topic.links.map(([label, href]) => (
                <Link key={href} href={href} className="text-guilloche underline decoration-1 underline-offset-4">
                  {label}
                </Link>
              ))}
            </p>
          </div>
        )}
        {state.kind === "done" && <Answer result={state.result} />}
      </div>
    </>
  );
}

function Waiting() {
  return (
    <div className="flex flex-col items-center gap-2 py-6 text-center sm:flex-row sm:items-end sm:gap-0 sm:text-left">
      <div className="relative h-40 w-64 shrink-0">
        <TiedFile className="absolute inset-0 h-full w-full" />
        <LensMascot mood="curious" className="absolute -right-6 -top-10 h-28 w-28 -rotate-6" />
      </div>
      <p className="max-w-sm text-ink-soft sm:mb-6 sm:ml-10">
        Your answer is filed here, with every paragraph it relies on beside it.
      </p>
    </div>
  );
}

const STAGES: [Stage, string, string][] = [
  ["searching", "Finding the paragraphs in force", "Searching"],
  ["drafting", "Writing an answer from them only", "Writing"],
  ["checking", "Checking every citation and number", "Checking"],
];

function Reading({ question, stage, sources }: { question: string; stage: Stage; sources: Source[] }) {
  const at = STAGES.findIndex(([s]) => s === stage);
  return (
    <div className="py-6" role="status">
      <div className="flex items-center gap-5">
        <div className="relative h-24 w-24 shrink-0">
          <Seal size={96} className="turning absolute inset-0 text-guilloche/40" />
          <LensMascot mood="reading" className="absolute inset-2" />
        </div>
        <div>
          <p className="reading max-w-xl text-ink-soft">&ldquo;{question}&rdquo;</p>
          <ol className="mt-3 space-y-1.5 font-sans text-sm">
            {STAGES.map(([key, label], i) => (
              <li key={key} className={`flex items-center gap-2 ${i > at ? "text-ink-faint" : "text-ink"}`}>
                <span
                  aria-hidden="true"
                  className={`grid h-4 w-4 place-items-center rounded-full border text-[0.6rem] ${
                    i < at ? "border-guilloche bg-guilloche text-white" : i === at ? "turning border-stamp border-t-transparent" : "border-ink/25"
                  }`}
                >
                  {i < at ? "✓" : ""}
                </span>
                {label}
                {key === "searching" && sources.length > 0 && <span className="text-ink-faint">: {sources.length} found</span>}
              </li>
            ))}
          </ol>
        </div>
      </div>
      {sources.length > 0 && (
        <div className="mt-6 max-w-3xl">
          <p className="text-sm font-semibold text-ink-soft">Paragraphs found so far</p>
          <ul className="mt-2 divide-y divide-rule border-y border-rule">
            {sources.slice(0, 5).map((s) => (
              <li key={s.label} className="sources-in flex gap-3 py-2.5">
                <span className="figures w-16 shrink-0 font-sans text-sm font-bold text-stamp">{s.para_no.replace(/#\d+$/, "")}</span>
                <span className="min-w-0">
                  <span className="block truncate text-[0.8rem] text-ink-faint">{s.document_title.split(" (Updated")[0]}</span>
                  <span className="reading line-clamp-2 text-[0.92rem] text-ink-soft">{s.text}</span>
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-[0.8rem] text-ink-faint">The answer appears once every citation in it has been checked.</p>
        </div>
      )}
    </div>
  );
}
