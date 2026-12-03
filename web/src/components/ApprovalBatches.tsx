"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";

import { reopenBatch } from "@/app/admin/review/actions";

export type ApprovalBatch = { start: string; end: string; count: number; reviewer_id: string | null; reviewer: string | null };

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });

/** Recent approvals, one row per batch (a "Select all" is one batch), so a batch approved by
 *  mistake can go back to the review queue. */
export function ApprovalBatches({ batches }: { batches: ApprovalBatch[] }) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [message, setMessage] = useState<{ text: string; error: boolean } | null>(null);
  if (!batches.length) return null;

  function reopen(b: ApprovalBatch) {
    if (!window.confirm(`Send these ${b.count} approved obligations back to the review queue? They leave every team's tracker until they're approved again.`)) return;
    start(async () => {
      const res = await reopenBatch({ start: b.start, end: b.end, reviewer_id: b.reviewer_id }, b.count);
      if (res.ok) {
        setMessage({ text: `${b.count} sent back to review.`, error: false });
        router.refresh();
      } else setMessage({ text: res.message, error: true });
    });
  }

  return (
    <details className="mt-6 rounded-xl border border-ink/10 bg-sheet/60 px-4 py-3">
      <summary className="cursor-pointer text-sm font-semibold text-ink">
        Recent approvals ({batches.reduce((n, b) => n + b.count, 0)} in the last 30 days)
      </summary>
      <p className="mt-2 text-sm text-ink-soft">Approved something by mistake? Send that batch back to the review queue.</p>
      <ul className="mt-3 divide-y divide-rule text-sm">
        {batches.map((b) => (
          <li key={`${b.start}-${b.reviewer_id}`} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
            <span className="text-ink">
              <strong className="figures">{b.count}</strong> approved {b.count === 1 ? "" : "together "}
              <span className="figures text-ink-soft">
                {when(b.start)}
                {b.start.slice(0, 16) !== b.end.slice(0, 16) ? ` to ${when(b.end)}` : ""}
              </span>
              {b.reviewer && <span className="text-ink-faint"> by {b.reviewer}</span>}
            </span>
            <button type="button" disabled={pending} onClick={() => reopen(b)}
              className="rounded-lg border border-redtape/50 px-3 py-1 font-semibold text-redtape hover:bg-redtape/5 disabled:opacity-40">
              Send back to review
            </button>
          </li>
        ))}
      </ul>
      {message && <p role="status" className={`mt-2 text-sm ${message.error ? "text-redtape" : "text-guilloche"}`}>{message.text}</p>}
    </details>
  );
}
