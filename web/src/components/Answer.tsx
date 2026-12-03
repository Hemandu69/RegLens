"use client";

import Link from "next/link";
import { useState } from "react";

import { LensMascot } from "@/components/Illustrations";
import { formatDate, inForce, shortTitle, todayIso } from "@/lib/format";
import type { AskResult, Source } from "@/lib/types";
import { externalHref } from "@/lib/url";

const STAMP: Record<AskResult["status"], { text: string; tone: string }> = {
  answered: { text: "Cited", tone: "text-stamp" },
  not_covered: { text: "Not covered", tone: "text-ink-soft" },
  unsupported: { text: "Not verified", tone: "text-redtape" },
  unavailable: { text: "Sources only", tone: "text-guilloche" },
};

export function Answer({ result }: { result: AskResult }) {
  const [active, setActive] = useState<string | null>(null);
  const byLabel = new Map(result.sources.map((s) => [s.label, s]));
  const cited = new Set(result.claims.flatMap((c) => c.sources));
  const stamp = STAMP[result.status];
  const historyNotes = result.warnings.filter((w) => /amended|replaced|in force on/i.test(w));
  const otherNotes = result.warnings.filter((w) => !historyNotes.includes(w));

  function focusSource(label: string) {
    setActive(label);
    document.getElementById(`source-${label}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  return (
    <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)]">
      <article className="notesheet relative rounded-2xl border border-ink/10 py-7 pl-16 pr-6 shadow-[0_30px_60px_-40px_rgb(30_42_58/0.45)] max-sm:pl-8 sm:pr-10">
        <div className={`stamp stamp-press absolute right-5 top-5 px-3 py-1 text-sm font-extrabold uppercase ${stamp.tone}`}>
          {stamp.text}
        </div>
        <p className="figures text-sm text-ink-faint">
          {result.as_of === todayIso()
            ? "Rules in force today"
            : `Rules in force on ${formatDate(result.as_of)}`}
        </p>
        <h2 className="mt-1 max-w-[30ch] pr-24 text-xl font-bold leading-snug text-ink">{result.question}</h2>

        {result.status === "answered" ? (
          <div className="reading mt-5 space-y-4 text-ink">
            {result.claims.map((claim, i) => (
              <p key={i} className="claim-in" style={{ "--i": i } as React.CSSProperties}>
                {claim.text}{" "}
                {claim.sources.map((label) => {
                  const s = byLabel.get(label);
                  if (!s) return null;
                  return (
                    <button
                      key={label}
                      type="button"
                      onClick={() => focusSource(label)}
                      onMouseEnter={() => setActive(label)}
                      onMouseLeave={() => setActive(null)}
                      className="figures mx-0.5 inline-flex items-baseline rounded-md bg-stamp/10 px-1.5 py-0.5 align-baseline font-sans text-[0.8rem] font-semibold text-stamp hover:bg-stamp hover:text-white"
                      aria-label={`Source: paragraph ${s.para_no}`}
                    >
                      ¶&thinsp;{s.para_no}
                    </button>
                  );
                })}
              </p>
            ))}
            {result.missing && (
              <p className="text-[0.95rem] text-ink-soft">
                <span className="font-sans font-semibold text-ink">Not covered by these paragraphs: </span>
                {result.missing}
              </p>
            )}
          </div>
        ) : (
          <NotAnswered result={result} />
        )}

        {historyNotes.length > 0 && (
          <details className="redtape-edge mt-7 rounded-r-lg px-4 py-3">
            <summary className="cursor-pointer font-semibold text-redtape">
              {historyNotes.length === 1 ? "1 note on how this rule changed" : `${historyNotes.length} notes on how these rules changed`}
            </summary>
            <ul className="mt-2 space-y-1.5 text-[0.92rem] leading-relaxed text-ink-soft">
              {historyNotes.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          </details>
        )}
        {otherNotes.map((w) => (
          <p key={w} className="mt-4 text-[0.92rem] text-ink-soft">
            {w}
          </p>
        ))}

        <footer className="mt-8 border-t border-rule pt-4 text-[0.82rem] leading-relaxed text-ink-faint">
          <p>{result.disclaimer} Check the official text before acting on it.</p>
          {result.data_notice && <p className="mt-1">{result.data_notice}</p>}
          {result.provider && (
            <p className="mt-1">
              Written by {result.provider} ({result.model}){result.cached ? ", reused from an identical earlier question" : ""}.
            </p>
          )}
          {result.status === "answered" && result.answer_id && result.share_key && (
            <ShareButton answerId={result.answer_id} shareKey={result.share_key} />
          )}
        </footer>
      </article>

      {result.sources.length > 0 && (
        <aside aria-label="Sources">
          <h3 className="text-sm font-semibold text-ink-soft">
            {result.status === "answered" ? "Paragraphs this answer relies on" : "Closest paragraphs found"}
          </h3>
          <ol className="mt-3 divide-y divide-rule border-y border-rule">
            {result.sources.map((s) => (
              <SourceItem
                key={s.label}
                source={s}
                asOf={result.as_of}
                cited={cited.has(s.label)}
                active={active === s.label}
              />
            ))}
          </ol>
        </aside>
      )}
    </div>
  );
}

function NotAnswered({ result }: { result: AskResult }) {
  const message = {
    not_covered: "The directions RegLens holds don't answer this.",
    unsupported: "RegLens drafted an answer but couldn't verify every line against the sources, so it isn't shown.",
    unavailable: "Answering is paused right now. The closest paragraphs are listed so you can read them yourself.",
    answered: "",
  }[result.status];
  return (
    <div className="mt-5 flex items-start gap-5">
      <LensMascot mood="puzzled" className="h-24 w-24 shrink-0" />
      <div className="reading text-ink">
        <p>{message}</p>
        {result.reason && <p className="mt-2 text-[0.95rem] text-ink-soft">{result.reason}</p>}
        {result.status === "not_covered" && (
          <p className="mt-3 font-sans text-[0.92rem] text-ink-soft">
            <Link href="/coverage" className="text-guilloche underline decoration-1 underline-offset-4">
              See which directions RegLens covers
            </Link>
          </p>
        )}
      </div>
    </div>
  );
}

function SourceItem({ source: s, asOf, cited, active }: { source: Source; asOf: string; cited: boolean; active: boolean }) {
  const replaced = s.has_newer_version || Boolean(s.effective_to);
  const params = new URLSearchParams({ para: String(s.paragraph_id), as_of: asOf });
  return (
    <li
      id={`source-${s.label}`}
      className={`scroll-mt-24 py-4 transition-colors ${active ? "bg-highlight/35" : ""} ${replaced ? "redtape-edge pl-3" : ""}`}
    >
      <div className="flex items-baseline gap-3">
        <span className={`figures text-2xl font-extrabold tracking-tight ${cited ? "text-stamp" : "text-ink-faint"}`}>
          {s.para_no}
        </span>
        <span className="min-w-0 truncate text-sm text-ink-soft" title={s.document_title}>
          {shortTitle(s.document_title)}
        </span>
      </div>
      <p className="figures mt-0.5 text-[0.8rem] text-ink-faint">
        {s.ref_no ? `${s.ref_no}, ` : ""}
        <span className={replaced ? "text-redtape" : ""}>{inForce(s.effective_from, s.effective_to)}</span>
      </p>
      <p className="reading mt-2 line-clamp-4 text-[0.95rem] leading-relaxed text-ink">{s.text}</p>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <Link href={`/documents/${s.document_id}?${params}`} className="font-medium text-guilloche underline decoration-1 underline-offset-4">
          Read it in the document
        </Link>
        <a href={externalHref(s.document_url)} target="_blank" rel="noreferrer" className="text-ink-soft underline decoration-1 underline-offset-4 hover:text-ink">
          Official page on rbi.org.in
        </a>
      </div>
    </li>
  );
}

/** Makes a public link to this answer (question, answer and cited paragraphs only). */
function ShareButton({ answerId, shareKey }: { answerId: number; shareKey: string }) {
  const [state, setState] = useState<"idle" | "working" | "copied" | "shared" | "error">("idle");
  const [url, setUrl] = useState<string | null>(null);

  async function share() {
    setState("working");
    try {
      let link = url;
      if (!link) {
        const res = await fetch("/api/share", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ answer_id: answerId, key: shareKey }),
        });
        if (!res.ok) throw new Error();
        const { token } = (await res.json()) as { token: string };
        link = `${window.location.origin}/a/${token}`;
        setUrl(link);
      }
      if (navigator.share && window.matchMedia("(pointer: coarse)").matches) {
        await navigator.share({ title: "RegLens answer", url: link });
        setState("shared");
      } else {
        await navigator.clipboard.writeText(link);
        setState("copied");
      }
    } catch {
      setState(url ? "idle" : "error");
    }
  }

  return (
    <div className="mt-4 flex flex-wrap items-center gap-3 font-sans text-sm">
      <button
        type="button"
        onClick={share}
        disabled={state === "working"}
        className="rounded-lg border border-ink/20 px-3.5 py-1.5 font-semibold text-ink hover:border-stamp hover:text-stamp disabled:opacity-50"
      >
        {state === "working" ? "Making a link…" : "Share this answer"}
      </button>
      <span role="status" className="text-ink-soft">
        {state === "copied" && "Link copied. Anyone with it can read the question, answer and cited paragraphs."}
        {state === "shared" && "Shared."}
        {state === "error" && "Couldn't make a link right now."}
        {url && state !== "copied" && (
          <a href={url} className="ml-1 text-guilloche underline decoration-1 underline-offset-4">{url.replace(/^https?:\/\//, "")}</a>
        )}
      </span>
    </div>
  );
}
