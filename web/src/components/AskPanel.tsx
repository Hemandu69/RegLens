"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { Answer } from "@/components/Answer";
import { Seal } from "@/components/Guilloche";
import { LensMascot, TiedFile } from "@/components/Illustrations";
import { todayIso } from "@/lib/format";
import { BUSINESS_TYPES, type AskResult } from "@/lib/types";

const EXAMPLES = [
  "How long must customer identification records be kept?",
  "What is the maximum balance in a small account?",
  "Can a foreign student open an NRO account with just a passport?",
  "What does V-CIP mean?",
];

type State =
  | { kind: "idle" }
  | { kind: "asking"; question: string }
  | { kind: "done"; result: AskResult }
  | { kind: "error"; message: string };

const noSubscription = () => () => {};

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
  const [question, setQuestion] = useState("");
  // "Today" is read only in the browser: a prerendered page mustn't freeze a date.
  // The server snapshot is "", so the date field fills in on hydration.
  const today = useSyncExternalStore(noSubscription, todayIso, () => "");
  // Empty means "today"; a picked date is kept as typed.
  const [picked, setPicked] = useState("");
  const asOf = picked || today;
  const [business, setBusiness] = useState("");
  const [state, setState] = useState<State>({ kind: "idle" });
  const resultRef = useRef<HTMLDivElement>(null);
  const [focused, setFocused] = useState(false);
  const placeholder = useTypedPlaceholder(!focused && question === "" && state.kind !== "asking");

  async function ask(text: string) {
    const q = text.trim();
    if (q.length < 3) return;
    setState({ kind: "asking", question: q });
    try {
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          question: q,
          as_of: asOf && asOf !== today ? asOf : null,
          business_type: business || null,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setState({ kind: "error", message: data.detail ?? "RegLens couldn't answer that." });
        return;
      }
      setState({ kind: "done", result: data as AskResult });
      requestAnimationFrame(() =>
        resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }),
      );
    } catch {
      setState({ kind: "error", message: "RegLens isn't reachable right now. Try again in a minute." });
    }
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
            Ask about RBI KYC, digital lending, payment aggregator or prepaid instrument rules.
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

        <div className="mt-5 flex max-w-3xl flex-wrap gap-2" aria-label="Example questions">
          {EXAMPLES.map((ex) => (
            <button
              key={ex}
              type="button"
              onClick={() => {
                setQuestion(ex);
                void ask(ex);
              }}
              className="rounded-full border border-ink/15 bg-paper/80 px-3.5 py-1.5 text-left text-sm text-ink-soft transition-colors hover:border-guilloche hover:text-ink"
            >
              {ex}
            </button>
          ))}
        </div>
      </section>

      <div ref={resultRef} className="relative mx-auto mt-14 max-w-6xl scroll-mt-6 px-5 sm:px-8" aria-live="polite">
        {state.kind === "idle" && <Waiting />}
        {state.kind === "asking" && <Reading question={state.question} />}
        {state.kind === "error" && (
          <div role="alert" className="redtape-edge max-w-3xl rounded-r-xl bg-sheet px-5 py-4 text-ink">
            {state.message}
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

function Reading({ question }: { question: string }) {
  return (
    <div className="flex items-center gap-5 py-6" role="status">
      <div className="relative h-24 w-24 shrink-0">
        <Seal size={96} className="turning absolute inset-0 text-guilloche/40" />
        <LensMascot mood="reading" className="absolute inset-2" />
      </div>
      <div>
        <p className="font-semibold text-ink">Reading the directions in force…</p>
        <p className="reading mt-1 max-w-xl text-ink-soft">&ldquo;{question}&rdquo;</p>
      </div>
    </div>
  );
}
