"use client";

import { useState } from "react";

/** Subscribe to the team's due dates in a calendar app. The link is private: anyone with it
 *  sees the obligations with due dates (never notes), until its owner leaves the team. */
export function CalendarLink({ url }: { url: string }) {
  const [copied, setCopied] = useState(false);
  const webcal = url.replace(/^https?:/, "webcal:");
  return (
    <details className="group">
      <summary className="cursor-pointer list-none rounded-lg border border-ink/20 px-3.5 py-1.5 font-semibold hover:border-stamp hover:text-stamp">
        Add due dates to your calendar
      </summary>
      <div className="mt-3 max-w-xl rounded-xl border border-rule bg-sheet p-4 text-sm">
        <p className="text-ink-soft">
          Set a due date on any obligation and it appears in your calendar, repeating when the
          paragraph says the duty recurs. Notes are never included. Keep this link private.
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <a href={`https://calendar.google.com/calendar/r?cid=${encodeURIComponent(webcal)}`} target="_blank" rel="noreferrer"
            className="rounded-lg bg-stamp px-3 py-1.5 font-semibold text-white hover:bg-stamp-deep">
            Google Calendar
          </a>
          <a href={webcal} className="rounded-lg border border-ink/20 px-3 py-1.5 font-semibold hover:border-stamp">
            Apple or Outlook
          </a>
          <button type="button" className="rounded-lg border border-ink/20 px-3 py-1.5 font-semibold hover:border-stamp"
            onClick={async () => { await navigator.clipboard.writeText(url); setCopied(true); }}>
            {copied ? "Link copied" : "Copy link"}
          </button>
        </div>
      </div>
    </details>
  );
}
