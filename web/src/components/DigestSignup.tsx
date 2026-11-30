"use client";

import { useState } from "react";

const TYPES = [
  ["", "Every business type"],
  ["bank", "Banks"],
  ["digital_lender", "NBFCs and digital lenders"],
  ["payment_aggregator", "Payment aggregators"],
  ["ppi_issuer", "Wallet (PPI) issuers"],
] as const;

/** The Monday digest by email, no account needed. The API sends a confirmation link first. */
export function DigestSignup({ compact = false }: { compact?: boolean }) {
  const [state, setState] = useState<"idle" | "sending" | "done" | "error">("idle");
  const [message, setMessage] = useState("");

  async function submit(form: HTMLFormElement) {
    const data = new FormData(form);
    const type = String(data.get("business_type") ?? "");
    setState("sending");
    const res = await fetch("/api/subscribe", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        email: String(data.get("email") ?? "").trim(),
        business_types: type ? [type] : [],
        website: String(data.get("website") ?? "") || null,
      }),
    }).catch(() => null);
    if (res?.ok) {
      setState("done");
    } else {
      const body = res ? await res.json().catch(() => ({})) : {};
      setMessage(body.detail ?? "Couldn't sign you up right now. Try again in a minute.");
      setState("error");
    }
  }

  return (
    <div>
      <h2 className={`${compact ? "text-2xl" : "text-[clamp(1.5rem,2.6vw,2rem)]"} font-extrabold tracking-[-0.02em]`}>
        Get the changes every Monday
      </h2>
      <p className="mt-2 max-w-[34rem] text-ink-soft">
        What changed in the RBI rules RegLens tracks last week, checked by a person, in one
        email. No account needed. A quiet week sends nothing.
      </p>
      {state === "done" ? (
        <p role="status" className="mt-4 rounded-lg border border-guilloche/40 bg-paper px-4 py-3 text-ink">
          Check your inbox: press the link in our email to start the digest. Nothing is sent until you do.
        </p>
      ) : (
        <form
          className="mt-4 flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            void submit(e.currentTarget);
          }}
        >
          <div aria-hidden="true" className="absolute left-[-9999px] h-px w-px overflow-hidden">
            <label>
              Website
              <input name="website" tabIndex={-1} autoComplete="off" />
            </label>
          </div>
          <label className="flex min-w-[14rem] flex-1 flex-col gap-1 text-sm text-ink-soft">
            Your email
            <input name="email" type="email" required maxLength={254} autoComplete="email"
              className="rounded-lg border border-rule bg-paper px-3 py-2 text-ink" />
          </label>
          <label className="flex flex-col gap-1 text-sm text-ink-soft">
            Changes for
            <select name="business_type" className="rounded-lg border border-rule bg-paper px-3 py-2 text-ink">
              {TYPES.map(([v, l]) => (
                <option key={v} value={v}>{l}</option>
              ))}
            </select>
          </label>
          <button type="submit" disabled={state === "sending"}
            className="rounded-lg bg-stamp px-4 py-2 font-semibold text-white hover:bg-stamp-deep disabled:opacity-50">
            {state === "sending" ? "Signing up…" : "Sign up"}
          </button>
          {state === "error" && <p role="alert" className="w-full text-sm text-redtape">{message}</p>}
        </form>
      )}
    </div>
  );
}
