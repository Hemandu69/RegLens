"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { decideChapter } from "@/app/admin/review/actions";
import type { ReviewProgress } from "@/lib/types";

/** A link within the obligations queue (built here: functions can't be passed to the client). */
const link = (doc: string, chapter: string | null = null) =>
  `/admin/review?tab=obligations${doc ? `&doc=${doc}` : ""}${doc && chapter !== null ? `&chapter=${encodeURIComponent(chapter)}` : ""}`;

const short = (t: string) =>
  t.replace(/\s*\(\s*Updated.*$/i, "").replace(/^Reserve Bank of India \((.*?)\)\s*/i, "$1 ");

/** Review progress per direction: approved / rejected / waiting, then chapters to work through. */
export function ProgressPanel({
  docs,
  doc,
  chapter,
}: {
  docs: ReviewProgress[];
  doc: string;
  chapter: string | null;
}) {
  const current = docs.find((d) => String(d.document_id) === doc);
  return (
    <div className="mt-6 space-y-5">
      <ul className="grid grid-cols-[minmax(0,1fr)] gap-3 md:grid-cols-2">
        {docs.map((d) => {
          const reviewed = d.approved + d.rejected;
          const pct = (n: number) => `${d.total ? (n / d.total) * 100 : 0}%`;
          const active = String(d.document_id) === doc;
          return (
            <li key={d.document_id}>
              <Link
                href={link(active ? "" : String(d.document_id))}
                aria-current={active ? "page" : undefined}
                className={`block rounded-xl border px-4 py-3 transition-colors ${active ? "border-stamp bg-sheet" : "border-ink/10 bg-sheet/60 hover:border-stamp"}`}
              >
                <span className="flex items-baseline justify-between gap-3">
                  <span className="truncate text-sm font-semibold text-ink">{short(d.title)}</span>
                  <span className="figures shrink-0 text-xs text-ink-faint">
                    {reviewed} of {d.total} reviewed
                  </span>
                </span>
                <span className="mt-2 flex h-2 overflow-hidden rounded-full bg-rule" aria-hidden="true">
                  <span className="bg-guilloche" style={{ width: pct(d.approved) }} />
                  <span className="bg-redtape/70" style={{ width: pct(d.rejected) }} />
                </span>
                <span className="figures mt-1.5 flex gap-4 text-xs text-ink-soft">
                  <span>{d.approved} approved</span>
                  <span>{d.rejected} rejected</span>
                  <span className={d.pending ? "font-semibold text-stamp" : ""}>{d.pending} waiting</span>
                </span>
              </Link>
            </li>
          );
        })}
      </ul>

      {current && current.chapters.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-ink-soft">Chapter:</span>
          <Link
            href={link(doc)}
            aria-current={chapter === null ? "page" : undefined}
            className={`rounded-full border px-3 py-1 ${chapter === null ? "border-ink bg-ink text-paper" : "border-ink/15 hover:border-stamp"}`}
          >
            All ({current.pending})
          </Link>
          {current.chapters.map((c) => (
            <Link
              key={c.chapter}
              href={link(doc, c.chapter)}
              aria-current={chapter === c.chapter ? "page" : undefined}
              className={`max-w-[22rem] truncate rounded-full border px-3 py-1 ${chapter === c.chapter ? "border-ink bg-ink text-paper" : "border-ink/15 hover:border-stamp"}`}
            >
              {c.chapter || "Outside any chapter"} ({c.pending})
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

/** Decide a whole chapter. The count shown is sent back: if the queue changed, nothing happens. */
export function ChapterActions({ documentId, chapter, count }: { documentId: number; chapter: string; count: number }) {
  const router = useRouter();
  const [note, setNote] = useState("");
  const [pending, start] = useTransition();
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  const name = chapter || "outside any chapter";

  function run(decision: "approve" | "reject") {
    const verb = decision === "approve" ? "Approve" : "Reject";
    if (!window.confirm(`${verb} all ${count} obligations in ${name}? Each one goes to every team's tracker${decision === "approve" ? "" : " as rejected"}.`)) return;
    start(async () => {
      const res = await decideChapter(documentId, chapter, decision, count, note);
      if (res.ok) {
        setMessage({ text: `${count} ${decision === "approve" ? "approved" : "rejected"}.`, error: false });
        router.refresh();
      } else setMessage({ text: res.message, error: true });
    });
  }

  return (
    <div className="mt-4 flex flex-wrap items-center gap-3 rounded-xl border border-dashed border-ink/25 px-4 py-3 text-sm">
      <span className="text-ink-soft">
        Read them below first. Then decide all <strong className="figures text-ink">{count}</strong> in this chapter:
      </span>
      <button type="button" disabled={pending} onClick={() => run("approve")}
        className="rounded-lg bg-stamp px-3 py-1.5 font-semibold text-white hover:bg-stamp-deep disabled:opacity-40">
        Approve all {count}
      </button>
      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Reason, for rejecting"
        aria-label="Reason for rejecting the whole chapter" className="min-w-[12rem] rounded-lg border border-rule bg-sheet px-3 py-1.5" />
      <button type="button" disabled={pending || !note.trim()} onClick={() => run("reject")}
        className="rounded-lg border border-redtape/50 px-3 py-1.5 font-semibold text-redtape disabled:opacity-40">
        Reject all {count}
      </button>
      {message && <span role="status" className={message.error ? "text-redtape" : "text-guilloche"}>{message.text}</span>}
    </div>
  );
}
