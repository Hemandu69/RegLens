"use client";

import Link from "next/link";
import { useState } from "react";

/** Follow a direction (paraNo "") or one paragraph; emails arrive when a reviewed change to
 *  it is approved. Signed-out visitors get a link to sign in instead. */
export function FollowButton({
  documentId,
  paraNo,
  watchId,
  signedIn,
  label,
  compact = false,
}: {
  documentId: number;
  paraNo: string;
  watchId: number | null;
  signedIn: boolean;
  label: string;
  compact?: boolean;
}) {
  const [id, setId] = useState<number | null>(watchId);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const size = compact ? "px-2.5 py-1 text-[0.8rem]" : "px-3.5 py-1.5 text-sm";

  if (!signedIn) {
    return (
      <Link href="/signin" className={`inline-flex items-center gap-1.5 rounded-full border border-ink/20 font-semibold text-ink-soft hover:border-stamp hover:text-stamp ${size}`}>
        <Bell /> Sign in to follow
      </Link>
    );
  }

  async function toggle() {
    setBusy(true);
    setError(null);
    const res = id
      ? await fetch(`/api/watch?id=${id}`, { method: "DELETE" }).catch(() => null)
      : await fetch("/api/watch", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ document_id: documentId, para_no: paraNo }),
        }).catch(() => null);
    if (res?.ok) {
      setId(id ? null : ((await res.json()) as { id: number }).id);
    } else {
      const body = res ? await res.json().catch(() => ({})) : {};
      setError(body.detail ?? "Couldn't save. Try again.");
    }
    setBusy(false);
  }

  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <button
        type="button"
        onClick={toggle}
        disabled={busy}
        aria-pressed={id !== null}
        className={`inline-flex items-center gap-1.5 rounded-full border font-semibold transition-colors disabled:opacity-60 ${size} ${
          id ? "border-stamp bg-stamp text-white hover:bg-stamp-deep" : "border-ink/20 text-ink hover:border-stamp hover:text-stamp"
        }`}
      >
        <Bell filled={id !== null} />
        {(id ? "Following" : "Follow") + (label ? ` ${label}` : "")}
      </button>
      {error && <span role="alert" className="text-sm text-redtape">{error}</span>}
    </span>
  );
}

function Bell({ filled = false }: { filled?: boolean }) {
  return (
    <svg viewBox="0 0 20 20" className="h-3.5 w-3.5" aria-hidden="true">
      <path d="M10 2.5a5 5 0 0 0-5 5v3.2L3.5 13.5h13L15 10.7V7.5a5 5 0 0 0-5-5Z" fill={filled ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
      <path d="M8 15.5a2 2 0 0 0 4 0" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}
