"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { toCsv } from "@/lib/csv";

type Status = "covered" | "partly" | "missing";
type Item = {
  status: Status;
  score: number;
  passage: string | null;
  paragraph_id: number;
  document_id: number;
  document_title: string;
  ref_no: string | null;
  para_no: string;
  chapter: string | null;
  text: string;
};
type Result = { total: number; passages: number; counts: Record<Status, number>; items: Item[]; topic: string };

const TOPICS: [string, string][] = [
  ["kyc", "KYC and anti-money laundering"],
  ["digital_lending", "Digital lending and credit"],
  ["conduct", "Fair conduct and Key Fact Statements"],
  ["outsourcing", "Outsourcing"],
  ["fraud", "Fraud risk management"],
  ["payment_aggregators", "Payment aggregators"],
  ["ppi", "Prepaid instruments (wallets)"],
];
const BUSINESS: [string, string][] = [
  ["digital_lender", "NBFC or digital lender"],
  ["bank", "Bank"],
  ["payment_aggregator", "Payment aggregator"],
  ["ppi_issuer", "Wallet (PPI) issuer"],
  ["", "Any regulated entity"],
];
const LABEL: Record<Status, string> = { covered: "Covered", partly: "Partly", missing: "Missing" };
const TONE: Record<Status, string> = {
  covered: "border-guilloche/50 text-guilloche",
  partly: "border-stamp/50 text-stamp",
  missing: "border-redtape/50 text-redtape",
};

// A short, deliberately incomplete NBFC KYC policy for trying the check out.
const EXAMPLE = `Customer records
We keep records of all customer transactions for at least five years from the date of the transaction, and identification records for five years after the business relationship ends.

Periodic updation
KYC of high-risk customers is refreshed every two years, medium-risk every eight years and low-risk every ten years. Risk categorisation of accounts is reviewed every six months.

Video KYC
V-CIP is carried out only by trained officials, with liveness checks and geo-tagging. Recordings are stored on servers located in India.

Politically exposed persons
Opening an account for a PEP needs senior management approval. If an existing customer becomes a PEP, we get fresh approval to continue.

Non-profit customers
Customers that are non-profit organisations are registered on the DARPAN portal.`;

export function GapCheck() {
  const [topic, setTopic] = useState("kyc");
  const [business, setBusiness] = useState("digital_lender");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [show, setShow] = useState<Status | "all">("missing");

  // Prepare the topic's requirements on the server while the person pastes (first run is slow).
  useEffect(() => {
    void fetch("/api/gap-check/warm", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ topic, business_type: business || null }),
    }).catch(() => null);
  }, [topic, business]);

  async function run() {
    setBusy(true);
    setError(null);
    const res = await fetch("/api/gap-check", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ text, topic, business_type: business || null }),
    }).catch(() => null);
    const data = res ? await res.json().catch(() => ({})) : {};
    if (res?.ok) {
      setResult(data as Result);
      setShow((data as Result).counts.missing ? "missing" : "all");
      requestAnimationFrame(() => document.getElementById("gap-results")?.scrollIntoView({ behavior: "smooth" }));
    } else setError(data.detail ?? "Couldn't check right now. Try again in a minute.");
    setBusy(false);
  }

  function download() {
    if (!result) return;
    const csv = toCsv(
      ["Status", "Direction", "Reference", "Paragraph", "Requirement", "Closest passage in the policy", "Similarity"],
      result.items.map((i) => [LABEL[i.status], i.document_title, i.ref_no ?? "", i.para_no, i.text, i.passage ?? "", i.score]),
    );
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `reglens-gap-check-${result.topic}.csv` });
    a.click();
    URL.revokeObjectURL(url);
  }

  const shown = result ? result.items.filter((i) => show === "all" || i.status === show) : [];

  return (
    <>
      <form
        className="mt-8 rounded-2xl border border-ink/15 bg-sheet p-6 sm:p-8"
        onSubmit={(e) => {
          e.preventDefault();
          void run();
        }}
      >
        <div className="flex flex-wrap gap-4">
          <label className="flex flex-col gap-1 text-sm text-ink-soft">
            Topic
            <select value={topic} onChange={(e) => setTopic(e.target.value)} className="rounded-lg border border-rule bg-paper px-3 py-2 text-ink">
              {TOPICS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm text-ink-soft">
            Your business
            <select value={business} onChange={(e) => setBusiness(e.target.value)} className="rounded-lg border border-rule bg-paper px-3 py-2 text-ink">
              {BUSINESS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
        </div>
        <label className="mt-5 block text-sm text-ink-soft">
          Your policy
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={12}
            maxLength={60000}
            placeholder="Paste the policy text here: headings and paragraphs as they are."
            className="mt-1 block w-full resize-y rounded-lg border border-rule bg-paper px-3 py-2 font-[family-name:var(--font-literata)] text-[0.95rem] leading-relaxed text-ink"
          />
        </label>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button type="submit" disabled={busy || text.trim().length < 200}
            className="rounded-xl bg-stamp px-5 py-2.5 font-semibold text-white hover:bg-stamp-deep disabled:opacity-50">
            {busy ? "Checking every requirement…" : "Check the policy"}
          </button>
          <button type="button" onClick={() => { setTopic("kyc"); setBusiness("digital_lender"); setText(EXAMPLE); }}
            className="rounded-xl border border-ink/20 px-4 py-2.5 font-semibold text-ink hover:border-stamp hover:text-stamp">
            Try an example KYC policy
          </button>
          <span className="figures text-sm text-ink-faint">{text.length.toLocaleString("en-IN")} / 60,000 characters</span>
          {error && <p role="alert" className="w-full text-sm text-redtape">{error}</p>}
        </div>
      </form>

      {result && (
        <section id="gap-results" aria-label="Gap check results" className="mt-10 scroll-mt-6">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <h2 className="text-2xl font-extrabold tracking-[-0.02em]">
                {result.counts.missing} of {result.total} requirements look missing
              </h2>
              <p className="mt-1 text-sm text-ink-soft">
                Compared {result.passages} passages of your policy with {result.total} RBI requirements in force today.
              </p>
            </div>
            <button type="button" onClick={download} className="rounded-lg border border-ink/20 px-3.5 py-1.5 text-sm font-semibold hover:border-stamp hover:text-stamp">
              Download as CSV
            </button>
          </div>
          <div className="mt-4 flex h-3 overflow-hidden rounded-full bg-rule" aria-hidden="true">
            <span className="bg-guilloche" style={{ width: `${(result.counts.covered / result.total) * 100}%` }} />
            <span className="bg-stamp/60" style={{ width: `${(result.counts.partly / result.total) * 100}%` }} />
          </div>
          <div role="tablist" aria-label="Show" className="mt-5 flex flex-wrap gap-2 text-sm">
            {(["missing", "partly", "covered", "all"] as const).map((k) => (
              <button key={k} type="button" role="tab" aria-selected={show === k} onClick={() => setShow(k)}
                className={`rounded-full border px-3 py-1 ${show === k ? "border-ink bg-ink text-paper" : "border-ink/15 hover:border-stamp"}`}>
                {k === "all" ? `All (${result.total})` : `${LABEL[k]} (${result.counts[k]})`}
              </button>
            ))}
          </div>
          <ol className="mt-5 divide-y divide-rule border-y border-rule">
            {shown.slice(0, 200).map((i) => (
              <li key={i.paragraph_id} className="grid gap-4 py-5 md:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)]">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded-full border px-2.5 py-0.5 text-xs font-bold ${TONE[i.status]}`}>{LABEL[i.status]}</span>
                    <Link href={`/documents/${i.document_id}?para=${i.paragraph_id}`} target="_blank"
                      className="figures font-sans text-sm font-bold text-stamp underline decoration-1 underline-offset-4">
                      ¶ {i.para_no}
                    </Link>
                    <span className="truncate text-xs text-ink-faint">{i.chapter ?? i.document_title}</span>
                  </div>
                  <p className="reading mt-2 line-clamp-4 text-[0.95rem] leading-relaxed text-ink">{i.text}</p>
                </div>
                <div className="text-sm">
                  {i.passage ? (
                    <>
                      <p className="text-xs font-semibold text-ink-soft">Closest passage in your policy</p>
                      <p className="reading mt-1 rounded-lg border border-rule bg-paper px-3 py-2 leading-relaxed text-ink-soft">{i.passage}</p>
                    </>
                  ) : (
                    <p className="text-ink-faint">Nothing in the policy comes close.</p>
                  )}
                  <p className="figures mt-1 text-xs text-ink-faint">Similarity {i.score.toFixed(2)}</p>
                </div>
              </li>
            ))}
          </ol>
          {shown.length > 200 && <p className="mt-3 text-sm text-ink-faint">Showing 200 of {shown.length}. Download the CSV for all of them.</p>}
        </section>
      )}
    </>
  );
}
