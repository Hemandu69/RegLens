"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { askStreaming, type Stage } from "@/lib/askStream";
import { COVERAGE, parseCommand } from "@/lib/command";
import type { AskResult } from "@/lib/types";

/*
  The RegLens chat: the same cited answers as the ask box and the Slack command, in a panel
  on every page. Type a question, or "/reglens <question>" as in Slack. Each message stands
  on its own (no hidden memory of earlier ones), and an answer is only shown once every
  citation in it has been checked. The conversation stays in this browser tab.
*/

type Cite = { label: string; href: string };
type Msg =
  | { role: "you"; text: string }
  | { role: "bot"; kind: "help" | "error" | "note"; text: string }
  | { role: "bot"; kind: "working"; stage: Stage; found: number }
  | { role: "bot"; kind: "guide"; title: string; text: string; links: [string, string][] }
  | {
      role: "bot";
      kind: "answer";
      status: AskResult["status"];
      question: string;
      claims: { text: string; cites: Cite[] }[];
      reason: string | null;
    };

const ABOUT =
  "I answer questions about these RBI directions, citing the paragraph for every line:\n" +
  COVERAGE.map((c) => `• ${c}`).join("\n") +
  "\nAsk about any of them, for example “how long must KYC records be kept?”.";
const HELP =
  "Ask what the RBI directions say: every line of the answer cites its paragraph, and I say so when the directions don't cover it. " +
  "Try “how long must KYC records be kept?”, or start with nbfc:, bank:, pa: or ppi: to narrow it. " +
  "Each message is answered on its own, so ask follow-ups in full. " +
  "Ask me how to use RegLens too: “how do I get notified of changes?”, “where is the tracker?”. " +
  "Research assistant, not legal advice.";
const EXAMPLES = [
  "How long must KYC records be kept?",
  "nbfc: what is the cooling-off period on a digital loan?",
  "What must a Key Fact Statement contain?",
];
const STAGE: Record<Stage, string> = {
  searching: "Finding the paragraphs in force…",
  drafting: "Writing an answer from them only…",
  checking: "Checking every citation…",
};
const STORE = "reglens-chat";

function toAnswer(r: AskResult): Msg {
  const byLabel = new Map(r.sources.map((s) => [s.label, s]));
  return {
    role: "bot",
    kind: "answer",
    status: r.status,
    question: r.question,
    reason: r.reason,
    claims: r.claims.map((c) => ({
      text: c.text,
      cites: c.sources.flatMap((l) => {
        const s = byLabel.get(l);
        return s ? [{ label: `¶${s.para_no.replace(/#\d+$/, "")}`, href: `/documents/${s.document_id}?para=${s.paragraph_id}` }] : [];
      }),
    })),
  };
}

export function ChatWidget() {
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLOListElement>(null);

  // The conversation lives in this tab only.
  useEffect(() => {
    try {
      const saved = sessionStorage.getItem(STORE);
      if (saved) setMsgs(JSON.parse(saved) as Msg[]); // eslint-disable-line react-hooks/set-state-in-effect
    } catch {
      /* private mode or bad data: start fresh */
    }
  }, []);
  useEffect(() => {
    try {
      sessionStorage.setItem(STORE, JSON.stringify(msgs.filter((m) => m.role === "you" || m.kind !== "working").slice(-30)));
    } catch {
      /* storage full or blocked */
    }
    listRef.current?.lastElementChild?.scrollIntoView({ block: "end" });
  }, [msgs]);
  // Other parts of the site can open the chat with a question: dispatch "reglens:chat".
  const sendRef = useRef<(text: string) => void>(() => {});
  useEffect(() => {
    const onAsk = (e: Event) => {
      setOpen(true);
      const text = (e as CustomEvent<string>).detail;
      if (text) sendRef.current(text);
    };
    window.addEventListener("reglens:chat", onAsk);
    return () => window.removeEventListener("reglens:chat", onAsk);
  }, []);
  useEffect(() => {
    if (!open) return;
    inputRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  async function send(raw: string) {
    const text = raw.trim();
    if (!text || busy) return;
    setInput("");
    const parsed = parseCommand(text);
    if (parsed.kind === "guide") {
      const { title, answer, links } = parsed.topic;
      setMsgs((m) => [...m, { role: "you", text }, { role: "bot", kind: "guide", title, text: answer, links }]);
      return;
    }
    if (parsed.kind !== "ask") {
      setMsgs((m) => [...m, { role: "you", text }, { role: "bot", kind: "help", text: parsed.kind === "about" ? ABOUT : HELP }]);
      return;
    }
    setBusy(true);
    setMsgs((m) => [...m, { role: "you", text }, { role: "bot", kind: "working", stage: "searching", found: 0 }]);
    const replaceWorking = (next: Msg) =>
      setMsgs((m) => [...m.slice(0, -1), next]);
    const updateWorking = (patch: Partial<{ stage: Stage; found: number }>) =>
      setMsgs((m) => {
        const last = m[m.length - 1];
        return last && last.role === "bot" && last.kind === "working" ? [...m.slice(0, -1), { ...last, ...patch }] : m;
      });
    await askStreaming(
      { question: parsed.question, business_type: parsed.business },
      {
        sources: (s) => updateWorking({ found: s.length }),
        stage: (stage) => updateWorking({ stage }),
        answer: (r) => replaceWorking(toAnswer(r)),
        error: (text) => replaceWorking({ role: "bot", kind: "error", text }),
      },
    );
    setBusy(false);
  }

  // Keep the event listener pointed at the latest send() (it closes over current state).
  useEffect(() => {
    sendRef.current = (text: string) => void send(text);
  });

  return (
    <div className="no-print">
      {open && (
        <div
          role="dialog"
          aria-label="RegLens chat"
          className="fixed bottom-20 right-4 z-50 flex max-h-[min(36rem,calc(100vh-7rem))] w-[min(24rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-ink/15 bg-paper shadow-[0_30px_70px_-30px_rgb(30_42_58/0.55)]"
        >
          <div className="flex items-center justify-between border-b border-rule bg-sheet px-4 py-3">
            <div>
              <p className="font-bold text-ink">Ask RegLens</p>
              <p className="text-xs text-ink-faint">Cited answers. Type a question or /reglens …</p>
            </div>
            <button type="button" onClick={() => setOpen(false)} aria-label="Close the chat" className="rounded-lg px-2 py-1 text-ink-soft hover:bg-rule/60 hover:text-ink">
              ✕
            </button>
          </div>
          <ol ref={listRef} aria-live="polite" className="flex-1 space-y-3 overflow-y-auto px-4 py-4 text-[0.92rem]">
            {msgs.length === 0 && (
              <li className="space-y-2">
                <p className="text-ink-soft">{HELP}</p>
                <div className="flex flex-wrap gap-1.5">
                  {EXAMPLES.map((ex) => (
                    <button key={ex} type="button" onClick={() => void send(ex)} className="rounded-full border border-ink/15 px-2.5 py-1 text-left text-xs text-ink-soft hover:border-stamp hover:text-ink">
                      {ex}
                    </button>
                  ))}
                </div>
              </li>
            )}
            {msgs.map((m, i) => (
              <li key={i} className={m.role === "you" ? "flex justify-end" : ""}>
                {m.role === "you" ? (
                  <p className="max-w-[85%] rounded-2xl rounded-br-sm bg-stamp px-3 py-2 text-white">{m.text}</p>
                ) : m.kind === "working" ? (
                  <p role="status" className="flex items-center gap-2 text-ink-soft">
                    <span className="turning inline-block h-3.5 w-3.5 rounded-full border-2 border-stamp border-t-transparent" aria-hidden="true" />
                    {STAGE[m.stage]}
                    {m.found > 0 && <span className="text-ink-faint">({m.found} paragraphs)</span>}
                  </p>
                ) : m.kind === "answer" ? (
                  <div className="rounded-2xl rounded-bl-sm border border-rule bg-sheet px-3 py-2.5">
                    {m.status === "answered" && m.claims.length > 0 ? (
                      <div className="reading space-y-2 text-ink">
                        {m.claims.map((c, j) => (
                          <p key={j}>
                            {c.text}{" "}
                            {c.cites.map((ct) => (
                              <Link key={ct.href} href={ct.href} className="figures mx-0.5 rounded bg-stamp/10 px-1 font-sans text-[0.78rem] font-semibold text-stamp hover:bg-stamp hover:text-white">
                                {ct.label}
                              </Link>
                            ))}
                          </p>
                        ))}
                      </div>
                    ) : (
                      <p className="text-ink">
                        {m.status === "not_covered"
                          ? "The directions RegLens holds don't answer this."
                          : m.status === "unsupported"
                            ? "I couldn't verify every line of a draft, so I won't show it."
                            : "Answering is paused right now. Try again later."}
                      </p>
                    )}
                    <Link href={`/?q=${encodeURIComponent(m.question)}`} className="mt-2 inline-block text-xs text-guilloche underline decoration-1 underline-offset-4">
                      Open the full answer with its sources
                    </Link>
                  </div>
                ) : m.kind === "guide" ? (
                  <div className="rounded-2xl rounded-bl-sm border border-rule bg-sheet px-3 py-2.5">
                    <p className="font-semibold text-ink">{m.title}</p>
                    <p className="mt-1 whitespace-pre-line text-ink-soft">{m.text}</p>
                    <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1">
                      {m.links.map(([label, href]) => (
                        <Link key={href} href={href} className="text-guilloche underline decoration-1 underline-offset-4">
                          {label}
                        </Link>
                      ))}
                    </p>
                  </div>
                ) : (
                  <p className={`whitespace-pre-line ${m.kind === "error" ? "text-redtape" : "text-ink-soft"}`}>{m.text}</p>
                )}
              </li>
            ))}
          </ol>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void send(input);
            }}
            className="flex gap-2 border-t border-rule bg-sheet px-3 py-3"
          >
            <label htmlFor="chat-input" className="sr-only">Your question</label>
            <input
              id="chat-input"
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              maxLength={1000}
              placeholder="/reglens how long must KYC records be kept?"
              className="min-w-0 flex-1 rounded-lg border border-rule bg-paper px-3 py-2 text-sm text-ink"
            />
            <button type="submit" disabled={busy || !input.trim()} className="rounded-lg bg-stamp px-3 py-2 text-sm font-semibold text-white hover:bg-stamp-deep disabled:opacity-50">
              Ask
            </button>
          </form>
          <p className="bg-sheet px-4 pb-2 text-[0.7rem] text-ink-faint">Research assistant, not legal advice. Kept in this tab only.</p>
        </div>
      )}
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="fixed bottom-4 right-4 z-50 flex items-center gap-2 rounded-full bg-ink px-4 py-3 font-semibold text-paper shadow-[0_18px_40px_-18px_rgb(30_42_58/0.7)] hover:bg-stamp"
      >
        <svg viewBox="0 0 24 24" className="h-5 w-5" aria-hidden="true">
          <circle cx="10.5" cy="10.5" r="6.5" fill="none" stroke="currentColor" strokeWidth="2.2" />
          <path d="M15.5 15.5 L21 21" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" />
        </svg>
        {open ? "Close" : "Ask RegLens"}
      </button>
    </div>
  );
}

/** A button that opens the chat and asks a question in it (used on /recruiter). */
export function OpenChatButton({ question, children }: { question: string; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={() => window.dispatchEvent(new CustomEvent("reglens:chat", { detail: question }))}
      className="whitespace-nowrap font-semibold text-guilloche underline decoration-1 underline-offset-4"
    >
      {children}
    </button>
  );
}
