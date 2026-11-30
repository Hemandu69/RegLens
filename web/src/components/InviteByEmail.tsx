"use client";

import { useActionState, useState } from "react";

export type InviteResult = { status: "idle" | "sent" | "error"; email?: string; message?: string; at?: number };

/** Invite a colleague by email. Answers in place: sending, the invitation folds into a paper
 *  plane and flies off (skipped with reduced motion), then a Sent stamp. */
export function InviteByEmail({
  orgId,
  orgName,
  action,
}: {
  orgId: string;
  orgName: string;
  action: (prev: InviteResult, form: FormData) => Promise<InviteResult>;
}) {
  const [result, submit, pending] = useActionState(action, { status: "idle" });
  const [landed, setLanded] = useState<number>(); // the plane finished flying for this result
  const [dismissed, setDismissed] = useState<number>(); // "Invite another" pressed
  const active = result.status === "sent" && result.at !== dismissed;
  const reduced = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const view = !active ? "form" : reduced || landed === result.at ? "sent" : "flying";

  if (view === "flying") {
    return (
      <div className="relative mt-6 h-40" role="status" aria-label={`Sending the invitation to ${result.email}`}>
        <div className="note-fold absolute inset-x-0 top-2 overflow-hidden rounded-lg border border-ink/20 bg-paper shadow-[0_14px_30px_-18px_rgb(30_42_58/0.5)]">
          <div className="flex items-center justify-between border-b border-dashed border-ink/20 px-4 py-1.5 font-sans text-[0.7rem] font-bold text-stamp">
            <span>RegLens Post</span>
            <span className="text-ink-faint">Invitation</span>
          </div>
          <div className="space-y-1 px-4 py-3">
            <p className="font-sans text-[0.72rem] text-ink-faint">To: {result.email}</p>
            <p className="reading text-[0.95rem] text-ink">Join {orgName} on RegLens</p>
          </div>
        </div>
        <svg className="pointer-events-none absolute left-1/2 top-1/2 h-[160px] w-[380px] -translate-y-[60%] overflow-visible" aria-hidden="true">
          <path className="plane-trail" d="M 0 130 C 60 120 120 60 170 20 S 300 -60 380 -100" fill="none" stroke="var(--stamp)" strokeWidth="2" strokeLinecap="round" />
        </svg>
        <svg viewBox="0 0 48 32" className="plane-fly absolute left-1/2 top-1/2 h-8 w-11 text-stamp" aria-hidden="true"
          onAnimationEnd={() => setLanded(result.at)}>
          <path d="M2 16 L46 2 L30 30 L22 20 Z" fill="var(--sheet)" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
          <path d="M22 20 L46 2 M22 20 L20 29 L27 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
        </svg>
      </div>
    );
  }

  if (view === "sent") {
    return (
      <div role="status" className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-guilloche/40 bg-sheet px-4 py-3">
        <span className="stamp stamp-press px-2.5 py-0.5 font-sans text-base font-extrabold">Sent</span>
        <p className="text-ink">
          Invitation sent to <strong>{result.email}</strong>. They&rsquo;ll get the code and a link to join.
        </p>
        <button type="button" onClick={() => setDismissed(result.at)}
          className="text-sm text-guilloche underline decoration-1 underline-offset-4">
          Invite another
        </button>
      </div>
    );
  }

  return (
    <form action={submit} className="mt-6">
      <input type="hidden" name="org_id" value={orgId} />
      <label htmlFor="invite_email" className="text-sm font-semibold text-ink-soft">
        Or invite a colleague by email
      </label>
      <p className="text-sm text-ink-faint">They get the code and a link to join. Up to 20 invitations a day.</p>
      <div className="mt-2 flex flex-wrap gap-2">
        <input id="invite_email" name="email" type="email" required maxLength={254} placeholder="colleague@company.com"
          defaultValue={result.status === "error" ? result.email : ""}
          disabled={pending} className="min-w-0 flex-1 rounded-lg border border-rule bg-paper px-3 py-2 disabled:opacity-60" />
        <button type="submit" disabled={pending}
          className="rounded-lg bg-stamp px-4 py-2 font-semibold text-white hover:bg-stamp-deep disabled:opacity-60">
          {pending ? "Sending…" : "Send invitation"}
        </button>
      </div>
      {result.status === "error" && !pending && (
        <p role="alert" className="mt-2 text-sm text-redtape">{result.message}</p>
      )}
    </form>
  );
}
