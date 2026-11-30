"use client";

import { useState } from "react";

import { Postmark, WaveBand } from "@/components/Guilloche";
import { LensMascot } from "@/components/Illustrations";
import { Reveal } from "@/components/Reveal";

type State =
  | { kind: "idle" }
  | { kind: "sending" }
  | { kind: "flying"; note: string; from: string }
  | { kind: "sent" }
  | { kind: "error"; message: string };

/** Questions and feedback, as a postcard. Delivered to the owner's inbox by the API. */
export function ContactCard() {
  const [state, setState] = useState<State>({ kind: "idle" });

  async function send(form: HTMLFormElement) {
    const data = new FormData(form);
    setState({ kind: "sending" });
    try {
      const res = await fetch("/api/contact", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          name: String(data.get("name") ?? "").trim() || null,
          email: String(data.get("email") ?? "").trim(),
          message: String(data.get("message") ?? "").trim(),
          website: String(data.get("website") ?? "") || null,
        }),
      });
      if (res.ok) {
        const note = String(data.get("message") ?? "").trim();
        const from = String(data.get("name") ?? "").trim() || String(data.get("email") ?? "");
        form.reset();
        if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
          setState({ kind: "sent" });
        } else {
          setState({ kind: "flying", note, from });
          window.setTimeout(() => setState((s) => (s.kind === "flying" ? { kind: "sent" } : s)), 1900);
        }
      } else {
        const body = await res.json().catch(() => ({}));
        setState({ kind: "error", message: body.detail ?? "Couldn't send right now. Try again in a minute." });
      }
    } catch {
      setState({ kind: "error", message: "Couldn't send right now. Try again in a minute." });
    }
  }

  return (
    <section aria-labelledby="contact" className="mx-auto mt-28 max-w-6xl px-5 sm:px-8">
      <Reveal>
        <div className="relative grid overflow-hidden rounded-2xl border border-ink/15 bg-sheet shadow-[0_30px_60px_-44px_rgb(30_42_58/0.5)] md:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
          <div className="border-b border-dashed border-ink/20 p-7 sm:p-9 md:border-b-0 md:border-r">
            <h2 id="contact" className="text-[clamp(1.6rem,3vw,2.3rem)] font-extrabold leading-[1.08] tracking-[-0.03em]">
              Questions or feedback?
            </h2>
            <p className="mt-3 max-w-[30rem] leading-relaxed text-ink-soft">
              A rule RegLens should cover, an answer that looked wrong, or an idea for your team. Send
              it here and it lands in the RegLens inbox, where a person reads every message.
            </p>
            <div className="mt-6 flex items-center gap-3 text-sm text-ink-faint">
              <LensMascot mood="reading" className="h-14 w-14 shrink-0" />
              Please don&rsquo;t include confidential customer data.
            </div>
          </div>

          <div className="relative p-7 sm:p-9">
            <Postmark top="RBI" bottom="POST" className="pointer-events-none absolute -right-6 -top-6 w-36 opacity-70" />
            {state.kind === "flying" ? (
              <Flight note={state.note} from={state.from} />
            ) : state.kind === "sent" ? (
              <div role="status" className="flex h-full flex-col justify-center gap-3 py-8">
                <span className="stamp stamp-press self-start px-3 py-1 font-sans text-lg font-extrabold">Sent</span>
                <p className="text-ink">Thanks, your message is on its way. We&rsquo;ll reply to your email.</p>
                <button type="button" onClick={() => setState({ kind: "idle" })}
                  className="self-start text-sm text-guilloche underline decoration-1 underline-offset-4">
                  Send another
                </button>
              </div>
            ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void send(e.currentTarget);
                }}
                className="space-y-4"
              >
                {/* Honeypot: hidden from people, filled in by bots. */}
                <div aria-hidden="true" className="absolute left-[-9999px] h-px w-px overflow-hidden">
                  <label>
                    Website
                    <input name="website" tabIndex={-1} autoComplete="off" />
                  </label>
                </div>
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="block text-sm text-ink-soft">
                    Your name
                    <input name="name" maxLength={100} autoComplete="name"
                      className="mt-1 block w-full border-0 border-b border-ink/25 bg-transparent px-0 py-1.5 text-ink focus:border-stamp focus:ring-0" />
                  </label>
                  <label className="block text-sm text-ink-soft">
                    Your email
                    <input name="email" type="email" required maxLength={254} autoComplete="email"
                      className="mt-1 block w-full border-0 border-b border-ink/25 bg-transparent px-0 py-1.5 text-ink focus:border-stamp focus:ring-0" />
                  </label>
                </div>
                <label className="block text-sm text-ink-soft">
                  Message
                  <textarea name="message" required minLength={10} maxLength={4000} rows={4}
                    className="mt-1 block w-full resize-y rounded-lg border border-ink/15 bg-paper/60 px-3 py-2 leading-relaxed text-ink"
                    style={{ backgroundImage: "repeating-linear-gradient(transparent 0 27px, rgb(30 42 58 / 0.08) 27px 28px)" }} />
                </label>
                <div className="flex flex-wrap items-center gap-3">
                  <button type="submit" disabled={state.kind === "sending"}
                    className="rounded-xl bg-stamp px-5 py-2.5 font-semibold text-white hover:bg-stamp-deep disabled:opacity-50">
                    {state.kind === "sending" ? "Sending…" : "Send message"}
                  </button>
                  {state.kind === "error" && (
                    <p role="alert" className="text-sm text-redtape">{state.message}</p>
                  )}
                </div>
              </form>
            )}
          </div>
        </div>
      </Reveal>
    </section>
  );
}

/** The message as a little cheque-style note that folds into a paper plane and flies off. */
function Flight({ note, from }: { note: string; from: string }) {
  return (
    <div className="relative h-64" role="status" aria-label="Sending your message">
      <div className="note-fold absolute inset-x-2 top-6 overflow-hidden rounded-lg border border-ink/20 bg-paper shadow-[0_14px_30px_-18px_rgb(30_42_58/0.5)]">
        <div className="flex items-center justify-between border-b border-dashed border-ink/20 px-4 py-2 font-sans text-[0.7rem] font-bold text-stamp">
          <span>RegLens Post</span>
          <span className="figures text-ink-faint">No. {String(note.length).padStart(4, "0")}</span>
        </div>
        <WaveBand className="h-5 w-full text-guilloche/60" />
        <div className="space-y-1.5 px-4 pb-4 pt-2">
          <p className="font-sans text-[0.72rem] text-ink-faint">Pay attention to: the RegLens team</p>
          <p className="reading line-clamp-2 text-[0.9rem] text-ink">{note}</p>
          <p className="text-right font-sans text-[0.72rem] italic text-ink-soft">from {from}</p>
        </div>
      </div>
      <svg className="pointer-events-none absolute left-1/2 top-1/2 h-[260px] w-[420px] -translate-y-[60%] overflow-visible" aria-hidden="true">
        <path className="plane-trail" d="M 0 130 C 60 120 120 60 170 20 S 300 -60 380 -100" fill="none" stroke="var(--stamp)" strokeWidth="2" strokeLinecap="round" />
      </svg>
      <svg viewBox="0 0 48 32" className="plane-fly absolute left-1/2 top-1/2 h-9 w-12 text-stamp" aria-hidden="true">
        <path d="M2 16 L46 2 L30 30 L22 20 Z" fill="var(--sheet)" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
        <path d="M22 20 L46 2 M22 20 L20 29 L27 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
      </svg>
    </div>
  );
}
